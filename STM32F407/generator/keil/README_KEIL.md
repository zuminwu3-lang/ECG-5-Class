# STM32F407VE 心电信号发生与AI分类一体化工程

整理后串口入口为上一级目录的 `uart_stm32.cmd`，Python主程序为 `../scripts/uart_stm32.py`。下文历史入口 `start_ecg_integrated.cmd` 对应这个新入口；本次未修改固件。

1. 用 Keil MDK5 打开 `MDK_Project/ECG_Ito_Generator_AI.uvprojx`。
2. 确认芯片为 STM32F407VETx、外部晶振8 MHz、USART1 PA9/PA10。
3. 编译并下载。默认串口115200-8-N-1。
4. `$P` 查询能力；`$G,seq,mask,bpm,seconds,seed,noise_permille` 开始发生；`$S,seq` 停止。
5. `$V,seq,mask,bpm,seed,noise_permille` 在板内生成10秒并执行AI闭环自检。
6. mask只能写1/2/4/8/16或NORM/MI/STTC/CD/HYP中的一个，不支持组合。

2026-10-21 分类版本：上位机`start_ecg_integrated.cmd`的发生目标和最终预测均在五类中选择一个；右侧提供数学排版方程。最终预测取最高模型概率，不使用生成目标。固件已重新编译，0错误0警告，Flash 165860 B，主SRAM 43856 B，尚未重新烧录。历史ZIP不会自动更新，不能将旧窗口与新固件混用。

新版窗口可以连接旧固件，在电脑端完成最终选择。新固件`$R`与`$V`回复含`decision=argmax`，预测mask仅一个置位；`raw_threshold_mask`保留原阈值结果作诊断，不作为最终分类。

> 仅用于科研、教学和算法测试，不是医疗设备或校准源。
