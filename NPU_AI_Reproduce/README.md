# STM32N647 心电发生与分类系统复现记录

本记录从现有 `NPU_AI` 最终工程出发，在独立目录 `NPU_AI_Reproduce` 中复现心电发生、CVAE 模板生成、伊藤随机模型融合、五分类 NPU 推理、LCD 显示和串口上位机。原始 `NPU_AI` 仅作为只读参考，复现过程中不修改或删除其中的文件。

系统在原有 250 Hz 五分类工程上加入波形发生、CVAE 解码和显示功能。命令输出保存在 `logs`，软件截图、实物照片与实验图保存在 `figures`。

> 路径约定：正文中的文件路径从 `NPU_AI_Reproduce` 起算；PowerShell 命令从其上一级工作区执行。下文 `<应用工程>` 指 `cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP`。命令按现有脚本入口整理，运行结果引用本次保存的日志。
>
> 本项目从已能运行的 N647 分类工程继续整合。分类模型、预处理、FSBL 和板级驱动沿用原工程；新增部分包括伊藤发生器、CVAE 解码器、发生与分类接口、LCD 和串口交互。原工程中的公共驱动和工具依赖保留在同级 `NPU_AI` 中。

## 项目概况

| 阶段 | 状态 | 当前结果 |
|---|---|---|
| 1. 环境检查 | 已完成 | 已记录 Python、STM32CubeIDE、STM32CubeProgrammer、STM32CubeMX、ST Edge AI 和 X-CUBE-AI 的本机路径或版本信息 |
| 2. Python 数学发生器 | 已完成 | 已按最终 C 参数建立独立 Python 参考程序，并生成五类、十二导联、相位、心率和噪声图 |
| 3. CVAE 模型训练 | 已完成 | 已独立运行 240 轮训练；本轮 ONNX 与原始 ONNX 的 SHA256 完全一致 |
| 4. AI 与伊藤模型融合 | 已完成 | 已核对单次 3.0 mV 缩放并运行冻结分类器闭环，独立设置为 45/45 一致 |
| 5. ST Edge AI 分析 | 已完成 | CPU/NPU 两条命令均完成；NPU 分析为 8 个纯软件 epoch、0 个硬件 epoch |
| 6. 底层配置比较 | 已完成 | 本机原 250 Hz 工程与整合工程逐文件比较完成 |
| 7. C 语言实现 | 已完成 | 四个核心源码、Python/C 数值比较和 16 项主机回归测试均完成 |
| 8. CubeIDE Release 构建 | 已完成 | 独立工程副本 Release 构建 0 errors、0 warnings |
| 9. 权重及完整 HEX | 已完成 | CRC、地址边界和四部分 HEX 合并均通过 |
| 10. 实物板验证 | 已完成 | 外部加载器选择、合并 HEX 烧录校验、LCD、串口、发生分类和 CSV 导出均有实物或软件截图记录 |

## 1. 开发环境

### 1.1 工作目录

当前工作区为：

```text
C:\STUDY\ecg5\ptbxl-ecg-analysis-main
```

复现目录为：

```text
C:\STUDY\ecg5\ptbxl-ecg-analysis-main\NPU_AI_Reproduce
```

本阶段执行的环境检查记录在：

```text
logs/01_environment_check.txt
logs/01_environment_summary.txt
```

### 1.2 Python 环境

![Python环境版本](figures/18_python_environment.png)

**图 1　PowerShell 中的 Python 与主要依赖版本检查**

工作区已有 `.venv`。实际执行版本检查得到：

| 软件 | 实际版本 |
|---|---|
| Python | 3.14.7 |
| NumPy | 2.5.3 |
| SciPy | 1.18.1 |
| PyTorch | 2.14.1+cpu |
| ONNX | 1.20.1 |
| ONNX Runtime | 1.31.1 |

检查命令：

```powershell
& '.\.venv\Scripts\python.exe' -c "import sys,numpy,scipy,torch,onnx,onnxruntime; print(sys.version); print(numpy.__version__, scipy.__version__, torch.__version__, onnx.__version__, onnxruntime.__version__)"
```

上述模块均能导入，因此本阶段不重新安装 Python 依赖。

### 1.3 STM32 工具

![STM32CubeIDE版本](figures/19_cubeide_version.png)

**图 2　本机 STM32CubeIDE 2.2.0 版本信息**

本机找到以下实际文件：

| 工具 | 版本或状态 | 路径 |
|---|---|---|
| STM32CubeIDE | 安装目录标识 2.2.0 | `C:\ST\STM32CubeIDE_2.2.0\STM32CubeIDE\stm32cubeidec.exe` |
| STM32CubeProgrammer | 2.23.0 | `C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe` |
| ST Edge AI Core | 4.1.0-20732 | `C:\ST\STEdgeAI\4.1\Utilities\windows\stedgeai.exe` |
| X-CUBE-AI | 已找到 10.2.0 与 10.2.1 工具目录 | `C:\Users\MI\STM32Cube\Repository\Packs\STMicroelectronics\X-CUBE-AI\10.2.1` |
| STM32CubeMX | 已安装 | `C:\Users\MI\AppData\Local\Programs\STM32CubeMX\STM32CubeMX.exe` |

ST Edge AI 的实际版本输出为：

```text
ST Edge AI Core v4.1.0-20732 33a7f37f5
STM32CubeAI 12.1.0-RC9
```

CubeProgrammer 的实际版本输出为：

```text
STM32CubeProgrammer v2.23.0
```

### 1.4 CubeMX 工程配置

在 STM32CubeMX 中打开原工程的 `.ioc`。使用已有 `.ioc` 查看引脚和时钟配置，并结合链接脚本、工程文件核对整合前后的底层设置。

### 1.5 准备运行目录

1. 在 PowerShell 中进入上述工作区，确认同级有原工程 `NPU_AI` 和复现目录 `NPU_AI_Reproduce`。
2. 选择已有 `.venv/Scripts/python.exe` 作为解释器，执行第 1.2 节的导入检查。
3. 检查 `Samples/fold9_raw_128.npz`、`training/train_ai_ito_generator.py` 和 `c_implementation` 中的源码。
4. 保留 `training/original_model` 中的原始模型。本次训练脚本的输出目录是 `training/retrained`。

```powershell
Set-Location 'C:\STUDY\ecg5\ptbxl-ecg-analysis-main'
Test-Path '.\NPU_AI_Reproduce\Samples\fold9_raw_128.npz'
Test-Path '.\.venv\Scripts\python.exe'
```

## 2. 心电波形发生原理与仿真

![系统总体结构](figures/10_system_architecture.png)

**图 3　STM32N647 心电发生、分类与输出模块关系**

### 2.1 方程与离散方法

最终发生器以二维随机振子给出心动周期的连续相位。令 $r=\sqrt{x^2+y^2}$、$\alpha=1-r$，则相位状态满足

$$
\mathrm{d}x=(\alpha x-\omega y)\mathrm{d}t-y\sigma_{\phi}\mathrm{d}W_{\phi},
$$

$$
\mathrm{d}y=(\alpha y+\omega x)\mathrm{d}t+x\sigma_{\phi}\mathrm{d}W_{\phi},
$$

其中 $\omega=2\pi f_{\mathrm{HR}}/60$，$f_{\mathrm{HR}}$ 的单位为 bpm。波形状态 $z$ 由六个高斯形态项驱动：

$$
\mathrm{d}z=\left[-z-\sum_{i=1}^{6}a_i\Delta\theta_i
\exp\left(-\frac{\Delta\theta_i^2}{2b_i^2}\right)\right]\mathrm{d}t
+\sigma_z\mathrm{d}W_z,
$$

$$
\Delta\theta_i=\mathrm{wrap}(\mathrm{atan2}(y,x)-\theta_i).
$$

板端采样率为 500 Hz，因此 $\Delta t=0.002\ \mathrm{s}$。Euler-Maruyama 离散中，布朗增量写成 $\Delta W\approx\sqrt{\Delta t}\,\xi$。C 语言实现用 12 个均匀随机数之和减去 6 近似标准正态随机变量，Python 参考程序复现了同一 xorshift32 随机数更新和 Irwin-Hall 近似。

最终固件把基线状态锁定为 0，不在波形生成后增加基线滤波。发生参数 $a_i$、$b_i$、$\theta_i$ 和胸导联系数直接读取最终 `ecg_generator_presets.h`，避免 Python 端和板端各维护一份参数。

### 2.2 Python 参考程序

| 步骤 | 操作 | 原因与检查结果 |
|---|---|---|
| 2.2.1 读取参数 | 在 `ito_reference.py` 的 `load_presets()` 中读取 C 端五类参数。 | 类别顺序、幅值、宽度和相位与固件一致。 |
| 2.2.2 建立随机状态 | 用相同种子初始化 xorshift32，再产生相位、增益和波形扩散所需的随机数。 | 固定种子时可重复比较 Python 和 C 的输出。 |
| 2.2.3 离散更新 | 在 `generate()` 中按 500 Hz 执行 Euler–Maruyama 更新。 | 每步为 0.002 s，先预热 1000 点。 |
| 2.2.4 形成十二导联 | 计算 I、II，再按导联关系及胸导联系数得到其余导联。 | 输出为 12×5000 的 10 秒数据。 |
| 2.2.5 绘图 | 调用 `--figures`，分别查看类别、导联、相位、心率和噪声变化。 | 第 2.3、2.4 节保存了对应结果。 |


参考程序位于：

```text
python_generator/ito_reference.py
```

实际运行命令为：

```powershell
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\python_generator\ito_reference.py' --figures
```

命令生成 5 幅图，终端输出保存在 `logs/02_python_generator.txt`。每次仿真先运行 1000 点预热，再保存 10 秒、12 导联、每导联 5000 点的数据。

### 2.3 五类波形

![五类伊藤心电发生结果](figures/02_five_classes.png)

**图 4　相同心率、噪声和随机种子下的五类 II 导联波形**

图 4 使用 75 bpm、噪声参数 120‰ 和随机种子 1234。五类 II 导联的实际幅值范围如下。

| 类别 | 最小值（mV） | 最大值（mV） |
|---|---:|---:|
| NORM | -0.141803 | 0.267688 |
| MI | -0.348369 | 0.976258 |
| STTC | -0.299357 | 1.229110 |
| CD | -0.645156 | 1.316375 |
| HYP | -0.385670 | 2.320199 |

这些数值来自 `python_generator/reference_summary.json`，属于 Python 数学发生器结果，还不是分类准确率或实物板测量结果。

### 2.4 十二导联、相位和参数对比

![NORM十二导联结果](figures/03_twelve_leads.png)

**图 5　NORM 类别的十二导联输出**

肢体导联由 I、II 导联的线性关系得到，V1～V6 由基础波形、斜率项和胸导联系数组合得到。STTC 类别使用单独标定的 I、II 和胸导联斜率系数，与最终 C 代码一致。

![随机相位轨迹](figures/04_phase_trajectory.png)

**图 6　随机相位状态 $(x,y)$ 的轨迹**

轨迹保持在单位圆附近，角速度由心率参数决定，扩散项使相位产生小幅随机扰动。

![不同心率对比](figures/05_heart_rate_comparison.png)

**图 7　50、75 和 120 bpm 的波形周期对比**

![不同噪声参数对比](figures/06_noise_comparison.png)

**图 8　噪声参数为 0‰、120‰ 和 300‰ 时的输出对比**

图 7 中心率变化直接改变振子角速度。图 8 中噪声参数同时控制相位、波形状态和增益的扩散强度，形态参数保持不变。

## 3. CVAE 模型训练

![CVAE模型结构](figures/11_cvae_architecture.png)

**图 9　CVAE 训练结构及部署到板端的解码器部分**

### 3.1 数据与划分

训练脚本副本位于 `training/train_ai_ito_generator.py`，输入为 `Samples/fold9_raw_128.npz`。脚本只使用恰好具有一个目标类别的记录，并按记录划分训练集和验证集，同一记录提取出的心拍不会跨越两个集合。

实际划分结果如下：

| 项目 | 数量 |
|---|---:|
| 训练记录 | 84 |
| 验证记录 | 20 |
| 训练心拍 | 817 |
| 验证心拍 | 217 |

训练记录的 NORM、MI、STTC、CD、HYP 数量依次为 45、14、14、5、6；验证记录依次为 11、4、3、1、1。训练前用 0.5 Hz 四阶高通滤波准备基线稳定的真实心拍目标。该滤波只用于训练目标提取，部署的解码器输出端没有同类滤波。

### 3.2 模型结构与损失

训练脚本中的数据处理和训练依次执行以下步骤。

| 步骤 | 操作 | 原因与输出 |
|---|---|---|
| 3.2.1 筛选记录 | `record_split()` 只保留标签和等于 1 的记录，再按类别打乱和划分。 | 同一记录的心拍只进入训练或验证中的一个集合。 |
| 3.2.2 稳定基线 | `baseline_locked_targets()` 使用四阶 0.5 Hz 高通滤波。 | 提取基线稳定的训练目标。 |
| 3.2.3 定位心拍 | `extract_beats()` 在 II 导联上检测峰，以相邻峰间距确定左右边界。 | 十二导联共用同一心拍时间位置。 |
| 3.2.4 统一模板 | 将每个心拍插值到 32 个相位点，减去端点连线，按 3.0 mV 缩放。 | 每个训练目标为 12×32 的归一化模板。 |
| 3.2.5 训练 CVAE | 编码器计算潜变量分布，解码器结合五类条件重建模板。 | 训练结束保留模型检查点和训练报告。 |
| 3.2.6 导出解码器 | 导出 ONNX 并与 PyTorch 输出比较。 | 部署只使用解码器，无需部署编码器。 |


条件变分自编码器（conditional variational autoencoder，CVAE）的编码器接收 $12\times32$ 的心拍和五类 one-hot 条件，输出 8 维潜变量的均值与对数方差。部署部分只保留解码器：

$$
\mathbf h_1=\mathrm{ReLU}(W_1[\mathbf c;\boldsymbol\xi]+b_1),
$$

$$
\mathbf h_2=\mathrm{ReLU}(W_2\mathbf h_1+b_2),
$$

$$
\mathbf T=W_3\mathbf h_2+b_3,
$$

其中 $\mathbf c\in\mathbb R^5$，$\boldsymbol\xi\in\mathbb R^8$，$\mathbf T\in\mathbb R^{12\times32}$。解码器含 27,520 个参数。总损失由波形均方误差、相邻相位差分误差、端点约束和 KL 散度组成。KL 权重在前 60 轮逐步增加到 0.002。

### 3.3 模型训练

原模型先复制到 `training/original_model`，本轮结果保存到 `training/retrained`，没有覆盖原模型。实际命令为：

```powershell
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\training\train_ai_ito_generator.py'
```

训练共运行 240 轮，日志保存在 `logs/03_cvae_training.txt`。验证集归一化均方误差的最低值为 0.00202704756520689，验证差分均方误差为 0.00228208838962018。

![CVAE训练曲线](figures/07_cvae_training_curve.png)

**图 10　CVAE 的训练损失和验证误差**

![CVAE验证模板](figures/08_cvae_validation_templates.png)

**图 11　验证集平均心拍与解码器生成模板**

### 3.4 ONNX 导出与原模型比较

解码器导出为 opset 17 的 ONNX。PyTorch 与 ONNX Runtime 的最大绝对输出差为 $5.960464477539063\times10^{-8}$。本轮 ONNX 与保留的原始 ONNX 哈希相同：

```text
578895502BB5C1FDD39BEE147E2EA8770166AD027CA3A8AF53655566113FD2B4
```

相同哈希表明固定数据、随机种子、代码和当前软件环境重复产生了同一模型文件。本结果只验证训练过程可重复，不构成临床生成真实性结论。训练数据来自 128 条开发子集，CD 和 HYP 的验证记录各只有 1 条。

## 4. AI 与伊藤模型融合

![AI与伊藤模型融合原理](figures/12_ai_ito_fusion.png)

**图 12　CVAE 形态模板与伊藤随机相位的融合过程**

### 4.1 融合方法

CVAE 解码器输出 $12\times32$ 的归一化心拍模板。固件用伊藤振子的连续相位 $\theta_t$ 计算相位位置，在相邻两个模板点之间做循环线性插值：

$$
\widetilde{T}_{l}(\theta_t)=(1-\lambda)T_{l,k}+\lambda T_{l,(k+1)\bmod32}.
$$

随后将模板换算为 mV，并与伊藤形态混合：

$$
e_l(t)=0.90e_l^{\mathrm{Ito}}(t)+0.10\times3.0\times G_t\widetilde{T}_{l}(\theta_t).
$$

其中 $G_t$ 是缓慢变化的增益状态。伊藤模型提供连续相位、心率和随机扰动，CVAE 解码器提供类别条件下的十二导联形态。

### 4.2 幅值缩放核对

`ai_ito_decoder.c` 的输出保持训练时的归一化幅值。`ecg_generator.c` 在插值后执行一次 `* 3.0f * g->gain`，对应训练脚本中的 `SCALE_MV = 3.0`。因此 Python 闭环测试传给 C 发生器的模板也必须保持归一化，不能在 Python 中先乘 3.0，否则会发生两次缩放。

原 `evaluate_hybrid.py` 在送入 C 动态库前执行过一次 `* 3.0`。复现副本 `fusion/evaluate_hybrid.py` 删除了这次预缩放，并在报告中写入幅值约定。最终固件本身没有重复缩放，因为 `app.c` 把 `ai_ito_decoder_run()` 的归一化结果直接传给 `ecg_generator_set_ai_template()`。

### 4.3 离线闭环结果

1. 用类别条件和随机潜变量运行 `training/retrained/ai_ito_beat_decoder.onnx`，得到归一化模板。
2. 将模板交给与固件相同的 C 发生器，使用 0.10 的 AI 混合比例生成十二导联波形。
3. 将生成数据送入冻结的 C 预处理和分类模型，比较目标类别与 top-1 预测。
4. 分别统计选择设置和独立设置，保存逐条概率、幅值与一致性结果。`evaluate_hybrid.py` 通过同级 `NPU_AI/Tools/tune_presets.py` 调用既有分类验证器。

```powershell
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\fusion\evaluate_hybrid.py'
```


闭环测试使用重新训练的 ONNX、与固件相同的 C 发生器、冻结的 C 预处理和冻结的五分类模型。实际命令输出保存在 `logs/04_hybrid_validation.txt`。选择集得到 29/30 一致，预先独立的 45 组设置得到 45/45 一致，平均目标概率边际为 0.38383025527000425。

![AI与伊藤闭环结果](figures/09_hybrid_closed_loop.png)

**图 13　独立 45 组设置中各类别的目标概率边际**

详细概率、幅值、剪裁比例和每组参数保存在 `fusion/hybrid_validation_corrected.json`。45/45 表示合成类别与冻结分类器 top-1 结果在这些设置中一致，不等同于患者诊断准确率。原始记录的真实标签、合成目标和分类预测属于三个不同概念，报告中不混用。

### 4.4 解码器数值一致性

复现直接调用已有测试函数，比较 RAW Float32 权重前向计算与 ONNX Runtime 输出，并核对固件权重地址、字节数和 CRC。两项检查均通过，日志为 `logs/04_ai_decoder_parity.txt`。

## 5. 模型部署分析

![ST Edge AI分析对比](figures/13_stedgeai_comparison.png)

**图 14　CPU 与 Neural-ART 分析报告中的资源和 epoch 结果**

![ST Edge AI CPU分析文本](figures/25_stedgeai_cpu_analysis.png)

**图 15　ST Edge AI Core 的 CPU 分析报告关键字段**

![ST Edge AI NPU分析文本](figures/26_stedgeai_npu_analysis.png)

**图 16　Neural-ART 分析中的软件与硬件 epoch 统计**

对本轮重新导出的 ONNX 分别执行 CPU 与 Neural-ART 分析，命令输出保存在 `logs/05_stedgeai_cpu.txt` 和 `logs/05_stedgeai_npu.txt`，原始报告在 `stedgeai/CPU` 与 `stedgeai/NPU`。CPU 报告给出 27,616 MACC、110,080 B 权重和 1,792 B 激活；输入为 13 个 Float32，输出为 384 个 Float32。

Neural-ART 分析接受该模型，但 8 个执行 epoch 全部是 Float32 软件 epoch，混合及纯硬件 epoch 均为 0。报告中的 NPU RAM5 仅分配 3 KiB 激活，107.5 KiB 权重置于 octoFlash。这说明对当前小型全连接 Float32 解码器启用 NPU 图不会获得硬件 epoch。最终固件因而采用 Cortex-M55 上的手写三层前向计算，并保持 110,080 B 权重的固定布局。这个选择来自实际工具报告，不是根据板卡名称推断。

本阶段保存的是 ST Edge AI CLI 生成的分析报告。图 14～16整理自这些报告中的资源占用和 epoch 字段，不作为 ST Edge AI 图形界面的运行截图。

### 5.1 执行 CPU 分析

从工作区运行下列命令。参数与保存的分析报告一致。

```powershell
& 'C:\ST\STEdgeAI\4.1\Utilities\windows\stedgeai.exe' analyze --target stm32n6 --model 'NPU_AI_Reproduce\training\retrained\ai_ito_beat_decoder.onnx' --name ai_ito_gen --output 'NPU_AI_Reproduce\stedgeai\CPU' --no-workspace --with-report
```

打开 `stedgeai/CPU/ai_ito_gen_analyze_report.txt`，核对输入输出尺寸、参数数量、MACC 和内存占用。

### 5.2 执行 Neural-ART 分析

```powershell
& 'C:\ST\STEdgeAI\4.1\Utilities\windows\stedgeai.exe' analyze --target stm32n6 --st-neural-art --model 'NPU_AI_Reproduce\training\retrained\ai_ito_beat_decoder.onnx' --name ai_ito_gen --output 'NPU_AI_Reproduce\stedgeai\NPU' --no-workspace --with-report
```

打开 `stedgeai/NPU/ai_ito_gen_analyze_report.txt`，查看各 epoch 的执行类型。本次结果支持在 Cortex-M55 上执行 Float32 解码器，分类模型仍沿用 NPU 推理。

## 6. 硬件配置与工程整合

![底层配置继承关系](figures/15_configuration_inheritance.png)

**图 17　原 250 Hz 分类工程与整合工程的继承和新增内容**

![CubeMX引脚配置](figures/22_cubemx_pinout_overview.png)

**图 18　STM32N647 工程的 CubeMX 引脚与外设配置总览**

![CubeMX时钟配置](figures/23_cubemx_clock_overview.png)

**图 19　工程时钟树配置总览**

![链接脚本内存配置](figures/24_linker_memory.png)

**图 20　应用链接脚本中的 MEMORY 地址配置**

配置比较以本机保留的原始 `NPU/SoftwarePackage/.../998_ECG250_BoardPP` 为 250 Hz 分类工程，以 `NPU_AI` 为最终整合工程。比较结果保存在 `config_compare/config_comparison.json` 和 `logs/06_config_compare.txt`。

| 配置项 | 比较结果 |
|---|---|
| 芯片与供电 | `.ioc` 完全相同：STM32N647X0HxQ、VFBGA264、SMPS，VDDIO2/3 为 1.8 V |
| CPU/NPU 时钟 | `.ioc` 完全继承；CPU 800 MHz，NPU 的 RIF/内存配置未改 |
| USART1 | 完全继承：PE5 TX、PE6 RX，外设时钟 64 MHz；协议层增加发生命令 |
| XSPI1/2 | 完全继承；XSPI1 HyperRAM、XSPI2 OctoFlash，均为 200 MHz 配置值 |
| FSBL | MX25UM25645G 的 `.ioc` 和 FSBL 链接脚本 SHA256 相同 |
| LCD | 底层 LTDC、DMA2D、I2C2 初始化继承；新增 `ecg_lcd_ui.c` 只改应用显示内容 |
| NPU 内存池 | 分类模型和三个 NPU 权重段保持原布局，发生解码器不占用 NPU HW epoch |
| 应用链接脚本 | SHA256 相同，仍为 `ROMxspi2_RAMxspi1` |
| 工程文件 | `.cproject` 相同；`.project` 仅新增发生器、解码器和 LCD UI 的链接源码 |

发生权重新增 `0x70010000–0x7002ADFF`；应用从 `0x70100400` 开始且结束于 `0x70176580`，分类权重从 `0x70180000` 开始。配置比较只读现有文件，没有重新生成 `.ioc`。

### 6.1 核对原工程

1. 在 CubeMX 打开原工程的 `.ioc`，核对芯片、USART1、XSPI 和时钟树。
2. 对照整合工程的 `.ioc` 和链接脚本，确认发生功能接入前后板级配置一致。
3. 检查 `STM32CubeIDE/Appli/.project` 中的链接资源，使新增 C 文件指向应用源码。
4. 运行配置比较程序，结果写入 `config_compare/config_comparison.json`。

```powershell
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\config_compare\compare_configs.py'
```

## 7. 嵌入式程序实现

核心源码副本位于 `c_implementation`：

![CubeIDE工程源码树](figures/21_cubeide_source_tree.png)

**图 21　CubeIDE 中参与整合工程的应用源码结构**

- `ecg_generator.c`：xorshift32、Euler–Maruyama 更新、十二导联映射、AI 模板循环插值和连续采样状态；
- `ai_ito_decoder.c`：从 `0x70010000` 读取三层 Float32 权重，校验 CRC 后执行 13→32→64→384 前向计算；
- `ecg250_protocol.c`：解析发生、停止、分类、波形帧和状态命令；
- `app.c`：连接串口协议、滚动 10 秒缓冲、分类器、LCD 和 CSV 上位机数据流。

RAW 权重前向与 ONNX Runtime 的既有独立检查已经通过，见 `logs/04_ai_decoder_parity.txt`。完整 C/Python 发生器比较脚本为 `c_implementation/compare_python_c.py`；它调用由同一固件源码编译的 `generator_host.dll`，使用相同类别、心率、噪声和随机种子比较 12×5000 点。60,000 点的最大绝对误差为 0.000511046 mV，平均绝对误差为 0.000249802 mV，RMSE 为 0.000288395 mV。误差与 C 端输出到整数微伏再换算为 mV 的量化范围一致，结果保存在 `c_implementation/python_c_consistency.json` 和 `logs/07_python_c_consistency.txt`。

随后执行原工程的全部主机回归测试，设置 `PYTHONDONTWRITEBYTECODE=1` 以避免在原目录产生缓存。中文点阵、LCD 心率、连续流协议、CRC、分类决策和直接 SDE 输出等 16 项测试全部通过，耗时 1.582 s，详见 `logs/07_host_regression_tests.txt`。

### 7.1 接入发生与分类接口

| 步骤 | 源码位置 | 操作与作用 |
|---|---|---|
| 7.1.1 解码模板 | `ai_ito_decoder.c` | 读取发生权重，核对 CRC，执行三层全连接计算。 |
| 7.1.2 初始化发生器 | `app.c`、`ecg_generator.c` | 按类别、心率、噪声和种子建立发生状态，再挂接 AI 模板。 |
| 7.1.3 连续采样 | `ecg_generator.c`、`app.c` | 连续更新随机状态，把十二导联采样写入滚动缓冲。 |
| 7.1.4 选择分类数据 | `app.c`、`ecg250_protocol.c` | 以当前波形来源选择缓存，生成波形分类使用已生成的数据。 |
| 7.1.5 执行推理 | `app.c` | 将分类输入交给原预处理与三模型推理流程。 |
| 7.1.6 显示和返回 | LCD UI、`hardware_validation/uart.py` | 显示波形、分类状态和预测结果；生成状态下显示设定心率。 |

`app.c` 中接入模板的关键语句为：

```c
if(!ai_ito_decoder_run(label,seed,ai_beat_template))return 0;
if(!ecg_generator_init(&stream_generator,(uint8_t)(1u<<label),bpm,noise,seed))return 0;
if(!ecg_generator_set_ai_template(&stream_generator,ai_beat_template,0.10f))return 0;
```

这三步依次完成神经网络模板生成、随机动力学初始化和模板挂接。后续采样沿用同一发生器状态。

### 7.2 比较 Python 和 C 输出

`generator_host.c` 将固件发生器封装为主机动态库接口。已有 `generator_host.dll` 后，运行：

```powershell
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\c_implementation\compare_python_c.py'
```

脚本以相同参数比较 60,000 个值，输出最大绝对误差、平均绝对误差和 RMSE，并写入 `python_c_consistency.json`。上文所列结果来自此次保存的比较日志。

## 8. 工程编译

![复现证据汇总](figures/16_reproduction_evidence.png)

**图 22　本轮训练、测试、构建与打包结果汇总**

![CubeIDE Release构建结果](figures/27_cubeide_release_build.png)

**图 23　Release 构建控制台与零错误、零警告结果**

为了不修改原工程，最终工程副本保存在 `cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP`。本机执行 Release 构建时，工程通过原软件包目录使用 STM32N6 固件库、Middleware 和公共 BSP。GitHub 目录不保存指向本机绝对路径的 Junction；在另一台电脑上重新构建前，需要安装与原工程匹配的 STM32N6 SoftwarePackage，并保持工程所需的相对目录层级。仓库已经保存应用源码、CubeIDE 工程文件、构建日志和最终构建产物。

在本机依赖和相对目录层级就绪后执行 clean build，结果为：

```text
text=482840, data=840, bss=2536416
Build Finished. 0 errors, 0 warnings.
```

完整日志为 `logs/08_cubeide_release_build.txt`，产物复制到 `firmware/build_outputs`，包括 ELF（818,040 B）、BIN（483,712 B）、MAP 和应用 HEX。MAP 与 `objects.list` 中可检出 `ecg_generator.o`、`ai_ito_decoder.o`、`ecg250_protocol.o` 和 `app.o`，可确认这些源码参与了本次链接。

### 8.1 导入应用工程

1. 启动 STM32CubeIDE，选择工作空间。
2. 进入 **File → Import → General → Existing Projects into Workspace**。
3. 在 **Select root directory** 选择 `<应用工程>/STM32CubeIDE/Appli`，勾选 `998_ECG250_BoardPP_Appli`，点击 **Finish**。
4. 按 **F5** 刷新，核对应用 C 文件和头文件能在工程树中打开；公共软件包路径按工程的链接资源解析。

### 8.2 选择 Release 并构建

1. 右键应用工程，在 **Build Configurations → Set Active** 中选择 **Release**。
2. 在工程属性的链接器设置中确认使用已有 `ROMxspi2_RAMxspi1` 链接脚本。
3. 在 **Project → Clean** 中选中应用工程，再执行 **Build Project**。
4. 查看 Console 的错误数和警告数，打开 Release 中的 MAP 与 `objects.list`，核对四个应用模块已链接。
5. 保存应用 ELF、BIN、MAP 和 HEX 到 `firmware/build_outputs`。本次结果见本节编译日志和截图。

## 9. 权重导出与固件打包

![外部Flash地址映射](figures/14_flash_memory_map.png)

**图 24　FSBL、AI 发生权重、应用和三段分类权重的地址分配**

`firmware/export_firmware_weights.py` 从本轮 CVAE 检查点按固定顺序导出六组 Float32 参数。实际结果为 110,080 B，SHA256 为 `611feec1a29b75c97ed6afc3587e9c90f5f28d09f86a892abb989d463345e9ea`，CRC32 为 `0xA9333D41`，与固件常量一致。没有关闭或绕过完整性检查。

`firmware/package_reproduce.py` 使用本轮应用 HEX、本轮发生权重、已验证的 FSBL 和冻结分类权重生成 `firmware/complete_hex`。地址检查得到 0 个重叠，应用尾地址 `0x70176580` 低于分类权重起点 `0x70180000`。合并 HEX 的 SHA256 为：

```text
0e2fc052c58bb91a526fce60f80116442cd7fade0ab4ce6dd11e433bcd7b8407
```

全部分段地址和各文件哈希见 `firmware/complete_hex/package_audit.json`，命令日志为 `logs/09_export_weights.txt` 和 `logs/09_package_hex.txt`。

### 9.1 导出发生权重

`export_firmware_weights.py` 从 `firmware/ai_ito_cvae.pt` 读取检查点。将对应训练检查点放入该位置后，再执行导出。

```powershell
Copy-Item 'NPU_AI_Reproduce\training\retrained\ai_ito_cvae.pt' 'NPU_AI_Reproduce\firmware\ai_ito_cvae.pt'
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\firmware\export_firmware_weights.py'
```

按 `network.0`、`network.2`、`network.4` 的权重和偏置顺序，以小端 Float32 写出 RAW。查看 `firmware_weight_layout.json`，核对大小、起始地址和 CRC。

### 9.2 合并烧录文件

```powershell
& '.\.venv\Scripts\python.exe' 'NPU_AI_Reproduce\firmware\package_reproduce.py'
```

该脚本从原工程的 `Release/AI_ITO_CONTINUOUS_V4_20261216_161623` 取得 FSBL 与分类权重，从复现目录取得应用 HEX 和发生权重。四部分合并后，查看 `complete_hex/package_audit.json` 中的地址区间、CRC 与文件哈希。

| 文件 | 用途 |
|---|---|
| `01_FSBL_AI_MX25.hex` | 初始化启动环境和外部存储 |
| `02_N647_ECG_AI_ITO_CONTINUOUS_application.hex` | 运行发生、分类、通信及显示程序 |
| `03_ECG250_NPU_weights.hex` | 三个分类模型的冻结权重 |
| `04_AI_Ito_generator_weights.hex` | CVAE 解码器 Float32 权重 |
| `00_N647_ECG_AI_ITO_CONTINUOUS_ALL.hex` | 上述四部分的合并烧录文件 |

## 10. 烧录与运行结果

![复现技术路线](figures/17_reproduction_workflow.png)

**图 25　项目从环境检查到实物板验证的复现路线**

按照项目烧录说明设置开发板，并在 STM32CubeProgrammer 中选择 MX25UM25645G 外部加载器。截图中的目标芯片为 STM32N647，Device ID 为 `0x486`，加载器映射起始地址为 `0x70000000`。

![外部加载器选择](figures/28_cubeprogrammer_external_loader.png)

**图 26　CubeProgrammer 中选中的 ATK-CNN647B MX25UM25645G 外部加载器**

![合并HEX待烧录](figures/29_cubeprogrammer_hex_ready.png)

**图 27　合并 HEX、校验编程选项和目标芯片连接状态**

![下载校验成功](figures/30_cubeprogrammer_success.png)

**图 28　合并 HEX 下载与校验成功日志**

烧录后将 BOOT0、BOOT1 恢复为 GND 并重新上电。LCD 能进入中文心电发生与分类界面，随后显示 STTC 目标、75 bpm、II 导联波形和读取进度。

![LCD启动界面](figures/31_lcd_startup.jpg)

**图 29　开发板上电后的 LCD 中文界面与等待波形状态**

![LCD发生波形](figures/32_lcd_sttc_generated_waveform.jpg)

**图 30　LCD 上的 STTC 目标波形、心率和读取进度**

![LCD分类结果](figures/33_lcd_sttc_classification.jpg)

**图 31　LCD 上完成 STTC 分类后的结果与进度显示**

电脑端通过 CH340 串口连接，能显示板端发生的 10 秒波形。STTC 发生结果完成后，对同一缓存执行分类，界面显示“目标 STTC、预测 STTC、一致”。NORM 类别也完成了波形显示。

![电脑端STTC发生](figures/35_pc_sttc_generation.png)

**图 32　电脑端显示的 STTC 生成波形**

![电脑端NORM发生](figures/36_pc_norm_generation.png)

**图 33　电脑端显示的 NORM 生成波形**

![生成波形分类](figures/37_generated_sttc_classification.png)

**图 34　对当前 STTC 生成波形分类并判定一致**

波形可以保存为 CSV。导出的文件包含 `time_s` 和 I、II、III、aVR、aVL、aVF、V1～V6 共十二导联，时间间隔为 0.002 s，对应 500 Hz。

![CSV十二导联输出](figures/38_csv_output.png)

**图 35　导出 CSV 的时间列和十二导联数据**

### 10.1 烧录操作

1. 准备本节的合并 HEX 与 `MX25UM25645G_ATK-CNN647B_ExtMemLoader.stldr`。
2. 连接开发板和 ST-LINK，在 CubeProgrammer 连接目标芯片，核对 STM32N647 与 Device ID。
3. 在 **External loaders** 选中本项目 MX25 外部加载器。
4. 在 **Erasing & Programming** 浏览选择合并 HEX，勾选 **Verify programming**。
5. 执行下载，待日志显示下载和校验成功后断开连接，按板卡启动配置重新上电。

### 10.2 打开串口面板

```powershell
& '.\.venv\Scripts\python.exe' -B -X utf8 'NPU_AI_Reproduce\hardware_validation\uart.py'
```

也可双击 `hardware_validation/启动串口.cmd`。选择板载 CH340 对应端口并连接，等待固件握手完成。通信参数由程序设置为 921600、8N1。

### 10.3 生成、分类与保存

| 步骤 | 操作 | 核对内容 |
|---|---|---|
| 10.3.1 生成波形 | 选择类别、心率、噪声和随机种子，开始生成。 | 电脑与 LCD 显示对应波形；生成心率显示设定值。 |
| 10.3.2 分类生成波形 | 缓存满 10 秒后，停止生成并对当前波形分类。 | 分类对象为生成缓存，显示目标类别、预测类别及是否一致。 |
| 10.3.3 显示样本 | 选择内置心电记录并显示，再分类当前波形。 | 当前数据源切换为所选记录，目标由样本标签确定。 |
| 10.3.4 保存 CSV | 使用面板的保存功能导出当前波形。 | 文件含时间列和十二导联，500 Hz 对应 0.002 s 时间间隔。 |

本次板端结果和软件画面见本节截图。重复实验时，使用同一组参数和同一个缓存窗口比较生成目标与分类结果。

## 11. 实验总结

系统完成了 Python 波形仿真、CVAE 训练与导出、C 语言发生器和分类器整合、Release 编译及固件打包。开发板运行结果包括 LCD 中文界面、心电波形显示、串口传输、当前波形分类和 CSV 导出。

主机验证中，独立的 45 组发生设置均与冻结分类器的 top-1 输出一致；实物截图记录了 STTC 生成波形的分类一致结果及 NORM 波形显示。训练数据范围和一致性指标含义见第 3、4 节。
