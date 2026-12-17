# STM32F407 前期实验

本目录保留项目在 STM32F407 上的分类基础和波形发生工作。**项目最终成果位于 [STM32N647](../STM32N647/README.md)。**

| 目录 | 内容 | 入口 |
|---|---|---|
| `generator` | F407 波形发生与分类整合、Keil 源码和串口 | [使用说明](generator/README.md) |
| `classification_base` | 原先仓库根目录的模型训练、分类部署、网页/API 和历史文档 | [分类基础记录](classification_base/README.md) |

## 波形发生实验入口

- 串口：`generator/uart_stm32.cmd`。
- Keil：`generator/keil/MDK_Project/ECG_Ito_Generator_AI.uvprojx`。
- 硬件说明：[README_KEIL.md](generator/keil/README_KEIL.md)。

F407 阶段用于建立数学发生器、串口交互和分类整合的实验基础。N647 阶段在其基础上继续开发 AI 模板融合、NPU 分类和 LCD 界面，不能混用两种芯片的固件。

`classification_base` 内原相对路径保持不变，运行其历史命令时先进入该目录。原 README 的日期、模型指标和验证状态描述对应当时版本，不代表 N647 最终系统。
