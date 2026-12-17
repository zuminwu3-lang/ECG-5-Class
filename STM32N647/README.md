# STM32N647 心电发生与分类系统

这是项目的最终实现。前期 F407 实验见 [STM32F407](../STM32F407/README.md)，新增算法、训练、接口和整合过程见[完整开发记录](NPU_AI_Reproduce/README.md)。

## 先选需要的入口

| 需要做什么 | 文件或目录 |
|---|---|
| 直接烧录 | [合并 HEX 与四段固件](NPU_AI_Reproduce/firmware/complete_hex/) |
| 查看烧录步骤 | [烧录说明](NPU_AI/烧录说明.md) |
| 打开电脑面板 | [NPU_AI/启动串口.cmd](NPU_AI/启动串口.cmd) |
| 查看上位机代码 | [NPU_AI/uart.py](NPU_AI/uart.py) |
| 首次安装串口依赖 | [NPU_AI/安装运行环境.cmd](NPU_AI/安装运行环境.cmd) |
| 打开 CubeIDE 工程 | [应用工程](NPU_AI/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/STM32CubeIDE/Appli/) |
| 查看发生与整合 C 代码 | [应用源码](NPU_AI/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Src/) |
| 查看 CVAE 训练 | [训练脚本](NPU_AI_Reproduce/training/train_ai_ito_generator.py) |
| 查看数学仿真 | [Python 发生器](NPU_AI_Reproduce/python_generator/ito_reference.py) |
| 核对结果 | [实验图](NPU_AI_Reproduce/figures/)、[日志](NPU_AI_Reproduce/logs/) |

## 运行顺序

1. 下载完整仓库，保留本目录下各文件夹的相邻关系。
2. 按烧录说明使用 ST-LINK 和匹配的 MX25UM25645G 外部加载器，烧录合并 HEX 并校验。
3. 按板卡要求恢复运行 BOOT 配置并完整断电重启。
4. 首次使用电脑端，进入 `NPU_AI` 双击 `安装运行环境.cmd`。
5. 双击 `NPU_AI/启动串口.cmd`，选择板载 CH340 端口并连接。
6. 生成波形，取得完整 10 秒缓存后执行“分类当前心电”，比较该缓存的目标和预测；通过文件菜单保存 CSV。

最终固件默认入口为 `NPU_AI_Reproduce/firmware/complete_hex/00_N647_ECG_AI_ITO_CONTINUOUS_ALL.hex`。不需要另外找 F407 的 Keil 固件。

![LCD 上的心电与分类](NPU_AI_Reproduce/figures/33_lcd_sttc_classification.jpg)

## 两个主要目录的分工

`NPU_AI` 是运行和开发软件包，包含上位机依赖、分类模型、发生器、CubeIDE 工程及共享驱动。其固件发布目录只保留本次归档采用的版本。

`NPU_AI_Reproduce` 是按阶段组织的开发报告和复现实验，包含 Python/C 对比、训练、部署分析、构建产物及打包校验。脚本会引用相邻的 `NPU_AI`，不要单独移动其中一个目录。

`NPU` 仅保留六份原分类配置，用于核对新增功能是否改变时钟、外设和链接布局，不是第三套运行入口。

目录整理只改变发布位置、依赖入口与说明，不改变发生方程、分类权重、LCD 驱动或 HEX 字节内容。
