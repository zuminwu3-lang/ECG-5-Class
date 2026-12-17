# STM32F407 心电分类与波形发生

## 运行入口

- 串口窗口：双击 `uart_stm32.cmd`，主程序为 `scripts/uart_stm32.py`。
- Keil 工程：`keil/MDK_Project/ECG_Ito_Generator_AI.uvprojx`。
- 保留的烧录文件：`keil/MDK_Project/Objects/ECG_Ito_Generator_AI.hex`。
- 硬件和命令说明：`keil/README_KEIL.md`；项目说明、流程 PDF 位于 `docs`。

本工程对应 STM32F407VETx（512 KB Flash），不是 STM32N647。串口沿用 115200、8-N-1。连接后先查询设备身份，再进行五类波形发生或分类；关闭其他占用同一端口的软件。

## 文件与依赖

`src` 保留电脑端发生器、预处理、分类和自动优化依赖；`outputs/distillation` 保留部署模型、串口样本与本地分类器检查点；`firmware/ecg_serial` 保留协议参考；`keil` 保留板端源代码、库和工程内部相对路径。

新电脑在本目录执行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.\uart_stm32.cmd
```

安装 Keil 和对应芯片支持包后打开上述工程；编译和烧录设置以工程及 `keil/README_KEIL.md` 为准。历史文档中的 `start_ecg_integrated.cmd` 已更名为当前 `uart_stm32.cmd`，旧 `outputs/generator/stm32_ito_generator_ai` 对应本目录 `keil`。

此次整理未修改固件和模型，也未重新上板验收。仅用于教学、科研和算法测试。
