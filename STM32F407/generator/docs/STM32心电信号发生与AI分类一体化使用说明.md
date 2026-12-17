# STM32心电信号发生与AI分类一体化使用说明

2026-10-21 更新：发生目标和最终预测都在五种分类中选一个，窗口写“分类”。识别器保留五个模型概率供调试，最终取最高概率，不读取目标标签参与选择。此前的ZIP/PDF是历史版本，不随源码修改自动更新。

## 1. 工程功能

本工程在原PTB-XL五标签INT8分类器上增加了可实时运行的伊藤随机动力心电发生器。两种功能位于同一个STM32F407VE固件中：

- 分类模式：保留 `$B/$D/$R` 命令，接收12×1000预处理心电，返回NORM、MI、STTC、CD、HYP概率。
- 发生模式：通过 `$G` 选择标签、心率、时长、随机种子和扩散强度，实时输出100 Hz十二导联心电。
- 板端自检模式：通过 `$V` 在STM32内部生成10秒波形、完成全局标准化与量化、调用五标签AI并返回一致性结果。

> 只用于科研、教学和算法测试，不是医疗设备、诊断工具或仪器校准源。

## 术语说明

| 术语 | 含义 |
|---|---|
| 上位机 | 与 STM32 通信的电脑程序。本项目中负责发送标签/心率命令、接收二进制采样、绘图、保存和执行与训练一致的预处理。 |
| 固件 | 编译后烧录到微控制器中运行的程序，包括主程序、外设驱动、心电发生器和 AI 分类器。 |
| STM32F407VETx | ARM Cortex-M4F 微控制器，本工程按 512 KiB Flash 和 128 KiB 主 SRAM 进行链接检查。`VE` 与 `VG` 的 Flash 容量不同，Keil 芯片选型不能混用。 |
| Keil MDK / ARMCC | Keil MDK 是 STM32 工程编辑、编译、链接和下载环境；ARMCC 5.06 是本工程已验证的编译器版本。 |
| STM32Cube.AI | 将 ONNX 分类模型转换为 STM32 可调用的 C 网络代码、权重和运行库。它用于分类器，不负责数学心电发生器。 |
| INT8 量化 | 把模型中的数值用 8 位整数近似表示，以降低存储和计算开销。输入数据必须按固定的 scale 和 zero-point 转换，不能直接强制转为 `int8`。 |
| 动力学发生器 | 通过状态方程随时间递推产生 P–QRS–T 波形，而不是从 Flash 循环播放一段预存数据。 |
| 伊藤 SDE | 带随机增量的状态方程。本工程将随机性加到相位、基线、幅值和垂直状态，用来生成可重复但不完全相同的拍间变化。 |
| Euler–Maruyama | 将连续时间随机方程变成 STM32 可以逐步计算的离散递推式。本工程一步对应 0.01 s。 |
| 随机种子 | 伪随机数发生器的初始值。参数和种子相同时，应产生同一波形，用于复现故障和做电脑/芯片对照。 |
| 多标签 | 真实心电可以同时有多个诊断大类，原网络也以此训练。当前演示只对目标明确的样本进行分类，网络概率保留，最终选择最大概率对应的类别。 |
| 位掩码 / mask | 每一个二进制位表示一个标签。发生命令仅允许1、2、4、8、16；例如6可表示分类结果MI+STTC，但不能作为发生目标。 |
| USART1 / 115200-8-N-1 | USART1 是 STM32 的串行通信外设。115200 是每秒符号数；8-N-1 表示 8 个数据位、无校验位、1 个停止位。 |
| 同步字 | 二进制帧开头的固定字节 `AA 55`。如果上位机从数据流中间开始读取，可以用它重新找到帧边界。 |
| 小端字节序 | 多字节整数的低有效字节先发送。上位机必须按相同字节序解码。 |
| CRC16-CCITT | 对每个二进制帧计算的 16 位循环冗余检查码。它能检出常见串口传输错误，但不是加密或身份认证。 |
| 闭环验证 | “指定标签→生成波形→预处理→分类”。分类一致只是发生功能检查，仍需使用形态、频谱和多样性指标评估真实性。 |

## 2. Keil工程

直接打开：

```text
outputs/generator/stm32_ito_generator_ai/MDK_Project/ECG_Ito_Generator_AI.uvprojx
```

编译生成的HEX：

```text
outputs/generator/stm32_ito_generator_ai/MDK_Project/Objects/ECG_Ito_Generator_AI.hex
```

工程条件：STM32F407VETx，Keil MDK5/ARMCC 5.06，USART1 PA9/PA10，115200-8-N-1，100 Hz。

## 3. 接线

| STM32F407VE | USB转串口 |
|---|---|
| PA9 / USART1_TX | RX |
| PA10 / USART1_RX | TX |
| GND | GND |

使用3.3 V TTL串口，不要将5 V串口电平直接到STM32 IO。

## 4. 发生命令

查询固件：

```text
$P
```

固件JSON的 `capabilities` 应包含 `classify`、`ito_generate` 和 `board_selftest`。

开始发生：

```text
$G,seq,mask,bpm,duration_s,seed,noise_permille
```

例如 `$G,1,2,75,10,1234,120` 表示生成10秒MI波形，75 bpm，种子1234，扩散强度0.12。

类别也可以直接写名称，例如：

```text
$G,1,MI,75,10,1234,120
$G,2,STTC,75,10,1234,120
```

| 标签 | mask |
|---|---:|
| NORM | 1 |
| MI | 2 |
| STTC | 4 |
| CD | 8 |
| HYP | 16 |

发生目标只能选择一个类别，不支持名称组合或多位 mask。`$G` 和 `$V` 都有此限制。停止命令为 `$S,seq`。需重新烧录本次编译的 HEX，芯片才会拒绝由第三方串口工具发送的混合命令；新版上位机本身已提前拒绝混合请求。

## 5. 二进制心电帧

每个采样点为39字节，多字节数据为小端：

| 偏移 | 长度 | 内容 |
|---:|---:|---|
| 0 | 2 | 同步字 `AA 55` |
| 2 | 1 | 版本1 |
| 3 | 1 | 帧类型1 |
| 4 | 4 | seq |
| 8 | 4 | 采样序号 |
| 12 | 1 | 标签mask |
| 13 | 24 | 12个int16导联值，单位μV |
| 37 | 2 | CRC16-CCITT |

导联顺序为 `I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6`。

## 6. 电脑端运行

图形化窗口（推荐）：

```powershell
.venv\Scripts\python.exe scripts\ecg_generator_gui.py
```

关闭其他串口助手，在窗口中选择开发板COM口、类别、心率、时长、随机种子和扩散强度，点击“生成并绘图”。程序会向STM32发送发生命令、检查二进制帧CRC，在窗口内显示十二导联曲线，并将数据和图像保存到`outputs/generator/gui/`。没有连接开发板时可在“数据来源”中选择“电脑本地模拟”检查界面。

一体化调试窗口（串口日志、波形发生、分类和伊藤参数）：

```powershell
.venv\Scripts\python.exe scripts\ecg_integrated_gui.py
```

也可以双击项目根目录的 `start_ecg_integrated.cmd`。修改后需要关闭旧窗口，再启动本目录中的新版；不要打开之前交付 ZIP 中的旧副本。

该窗口保持一个串口连接，通过“波形发生”和“分类”两个标签页切换功能。右侧以数学公式显示微分、求和、分式、下标以及参数中文含义，支持上下和左右滚动，不需要安装LaTeX。显示内容包括完整的五个状态方程（含Z方程的−Z项）、Euler–Maruyama递推、扩散系数、P–QRS–T/ST参数及十二导联投影。参数从当前电脑模型计算，不是读取芯片内部状态；需要与烧录固件版本一致。扩散控制量按串口协议量化至0.001后用于显示和生成。

分类页可发送真实PTB-XL验证样本，也可将当前10秒生成波形按训练流程预处理后送入同一块STM32。原128条验证样本全部保留，窗口筛选其中96条目标明确的记录并重新编号（0～95），图中显示原始ecg_id。共病记录不强行改标、不进入此次分类统计。

预测采用最高概率规则，概率相等时按NORM、MI、STTC、CD、HYP顺序选择第一个。低于0.5或前两名差值小于0.1时提示复核，但仍输出分类、仍计入正确率；这些提示界限不是新的临床校准阈值。五类概率原样显示，不做softmax伪装。概率排名替代原阈值列，最终“预测”只出现一次。

正确率按“最终预测=目标”计算，每条波形只计一次，不再将其他四类判阴性算作正确。发生波形与验证样本分开累计；表格“该类正确率”只统计目标属于该类的发送次数。每次结果及原始概率保存在`outputs/generator/classification/`。重复发送仍按次数统计，不等于独立测试集总体准确率。

现有96条验证记录的电脑C模型概率回放：原阈值完全匹配59/96，最高概率分类匹配73/96。该比较没有重训网络，不是新独立测试；HYP仅2/5正确，也未证明发生波形准确。详见`outputs/generator/classification_evaluation/分类决策核验.md`。

新版窗口兼容旧固件，由电脑端执行最终选择；新编译固件在`$R`、`$V`中直接输出分类，并标记`decision=argmax`。`raw_threshold_mask`仅为诊断字段。新固件需要配套新版窗口，旧ZIP未同步，不能混用。

本地参考模型：

```powershell
.venv\Scripts\python.exe scripts\ecg_generator_demo.py --labels MI --heart-rate 75
```

从COM5控制STM32：

```powershell
.venv\Scripts\python.exe scripts\ecg_generator_demo.py --port COM5 --labels MI --heart-rate 75
```

`--labels` 只接受NORM、MI、STTC、CD、HYP中的一个。程序会生成 `.npz` 原始数据和 `.png` 十二导联图。

生成后按原训练契约预处理，再送回同一块STM32五标签分类：

```powershell
.venv\Scripts\python.exe scripts\ecg_generator_demo.py --port COM5 --labels MI --duration 10 --verify-classifier
```

这个闭环由上位机执行与训练完全相同的去基线、带通和全局标准化，避免将未预处理波形直接送入分类器导致无效结果。

板端快速自检不需要回传波形，命令格式为：

```text
$V,seq,mask,bpm,seed,noise_permille
```

例如 `$V,3,MI,75,1234,120`。固件内部生成固定1000点，并返回 `selftest_result`，其中包含目标mask、五类概率、预测mask、`target_detected`、`exact_match` 和推理耗时。板端自检为资源受限近似路径，使用训练集全局均值/标准差但不重复执行主机端四阶带通与基线滤波；科研评价仍以 `--verify-classifier` 的精确闭环为准。

上位机调用板端快速自检：

```powershell
.venv\Scripts\python.exe scripts\ecg_generator_demo.py --port COM5 --labels MI --duration 10 --board-selftest
```

## 7. 重新打包和编译验证

```powershell
.venv\Scripts\python.exe scripts\package_generator_firmware.py
.venv\Scripts\python.exe scripts\verify_generator_firmware.py
```

打包脚本不会覆盖已存在的目标工程，避免丢失手工调试修改。

## 8. 当前边界

- 五种标签目前通过可解释的P-QRS-T/ST参数表控制，不是大型逐点神经网络解码器。
- 伊藤扩散项控制相位、基线、幅度和垂直状态的拍间变异。
- 标签参数是工程基线，还需后续从PTB-XL训练集拟合临床参数分布。
- 工程包含分类、发生和板端闭环自检三种模式；仍必须在具体开发板上做最终串口与时序验收。
