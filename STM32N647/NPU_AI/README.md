# NPU_AI：STM32N647 AI+伊藤心电发生与五分类项目

该目录汇总了项目提交与复现所需的电脑端程序、STM32CubeIDE工程、五分类模型、AI发生器、最终烧录文件、样本、测试和验证记录。最终成果导航见[上一级说明](../README.md)，完整实验截图和日志见[开发记录](../NPU_AI_Reproduce/README.md)。

## 直接使用

1. 按 `烧录说明.md` 烧录 `Release/AI_ITO_CONTINUOUS_V4_20261216_161623/00_N647_ECG_AI_ITO_CONTINUOUS_ALL.hex`。
2. 新电脑首次双击 `安装运行环境.cmd`。
3. 双击 `启动串口.cmd`，它直接运行根目录的 `uart.py`。
4. 连接 CH340 串口，选择类别并点击“开始生成”。板端连续生成十二导联心电，电脑显示预览；分类使用最近完整的 10 秒快照。
5. 点击“分类当前心电”，分类对象就是刚生成并显示的同一份波形；也可以显示内置目标样本后分类，或通过“文件”菜单导入标准 CSV 分类。

## 目录结构

| 内容 | 路径 |
|---|---|
| 根目录串口图形界面 | `uart.py`、`启动串口.cmd` |
| Python依赖 | `requirements.txt`、`安装运行环境.cmd` |
| 最终烧录文件 | `Release/AI_ITO_CONTINUOUS_V4_20261216_161623/` |
| STM32N647完整工程 | `SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/` |
| 五分类模型 | `Model/seed42`、`Model/seed43`、`Model/seed44` |
| AI+伊藤发生器 | `AI_Generator/` |
| PC端完整模块 | `PC/`，根目录同时提供可直接运行版本 |
| 演示样本与配置 | `Samples/`、`Profiles/`、`manifest.json` |
| 自动测试 | `Tests/` |
| 训练、转换和发布工具 | `Tools/` |
| 已保存的实验记录 | `../NPU_AI_Reproduce/logs/`、`../NPU_AI_Reproduce/figures/` |
| 本机运行输出 | `Evidence/`、`Exports/`，由程序按需创建 |

## 实现边界

- 发生端由条件生成网络给出类别相关心拍形态，伊藤随机模型负责相位、心率和随机扰动。
- 电脑端显示连续预览，分类时固定 10 秒数据快照，对同一份波形分类。
- 分类端使用三个冻结的 NPU 模型成员，板端完成 500 Hz 到 250 Hz 的既定预处理与分类。
- NORM、MI、STTC、CD、HYP 为互斥目标类别；界面不会把设定类别冒充为 NPU 预测结果。
- 本项目用于实验演示，不能替代医疗诊断。

烧录步骤以根目录 `烧录说明.md` 为准；更详细的模型与工程追溯信息见 `部署教程.md`、`转换核对记录.md` 和最终发布目录中的 `audit.json`。
