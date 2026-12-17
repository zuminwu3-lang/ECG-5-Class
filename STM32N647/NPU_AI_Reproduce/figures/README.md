# 报告图片索引

## 仿真与原理图

| 文件 | 内容 | 报告用途 |
|---|---|---|
| `02_five_classes.png` | Python 伊藤模型五类 II 导联 | 五类发生结果 |
| `03_twelve_leads.png` | NORM 十二导联 | 十二导联映射 |
| `04_phase_trajectory.png` | 随机相位轨迹 | 伊藤相位状态 |
| `05_heart_rate_comparison.png` | 50/75/120 bpm | 心率参数作用 |
| `06_noise_comparison.png` | 三档噪声参数 | 扩散强度作用 |
| `07_cvae_training_curve.png` | 240轮训练曲线 | CVAE训练过程 |
| `08_cvae_validation_templates.png` | 验证心拍与生成模板 | CVAE生成效果 |
| `09_hybrid_closed_loop.png` | 45组闭环边际 | 离线闭环验证 |
| `10_system_architecture.png` | 系统总体结构 | 总体方案 |
| `11_cvae_architecture.png` | CVAE与部署解码器 | 模型结构 |
| `12_ai_ito_fusion.png` | AI模板与伊藤相位融合 | 融合原理 |
| `13_stedgeai_comparison.png` | CPU/NPU分析摘要 | 执行方案选择 |
| `14_flash_memory_map.png` | 四部分HEX地址 | Flash布局 |
| `15_configuration_inheritance.png` | 原工程与整合工程关系 | 配置继承 |
| `16_reproduction_evidence.png` | 训练、测试、编译、打包摘要 | 复现证据汇总 |
| `17_reproduction_workflow.png` | 完整技术路线 | 复现流程 |

## 软件操作截图

| 文件 | 内容 | 使用建议 |
|---|---|---|
| `18_python_environment.png` | Python与依赖版本 | 正文 |
| `19_cubeide_version.png` | CubeIDE 2.2.0 | 正文 |
| `20_cubeprogrammer_version.png` | CubeProgrammer版本/连接 | 正文 |
| `21_cubeide_source_tree.png` | 整合源码树 | 正文 |
| `21a_cubeide_empty_workspace.png` | 导入前空工作区 | 可省略或附录 |
| `22_cubemx_pinout_overview.png` | 芯片引脚总览 | 正文 |
| `23_cubemx_clock_overview.png` | 时钟树总览 | 正文 |
| `23b_cubemx_clock_detail.png` | 时钟树细节1 | 附录 |
| `23c_cubemx_clock_peripherals.png` | 时钟树细节2 | 附录 |
| `24_linker_memory.png` | 链接脚本MEMORY段 | 正文 |
| `25_stedgeai_cpu_analysis.png` | CPU分析报告 | 正文 |
| `26_stedgeai_npu_analysis.png` | NPU epoch报告 | 正文 |
| `27_cubeide_release_build.png` | Release 0错误0警告 | 正文 |
| `28_cubeprogrammer_external_loader.png` | 外部加载器 | 正文 |
| `28b_cubeprogrammer_device_memory.png` | 设备存储器视图 | 附录 |
| `29_cubeprogrammer_hex_ready.png` | 合并HEX待烧录 | 正文 |
| `30_cubeprogrammer_success.png` | 下载校验成功 | 正文 |

## 硬件与上位机结果

| 文件 | 内容 | 使用建议 |
|---|---|---|
| `31_lcd_startup.jpg` | LCD启动/等待状态 | 正文 |
| `32_lcd_sttc_generated_waveform.jpg` | LCD STTC波形 | 正文 |
| `33_lcd_sttc_classification.jpg` | LCD STTC分类结果 | 正文 |
| `35_pc_sttc_generation.png` | 上位机STTC发生 | 正文 |
| `36_pc_norm_generation.png` | 上位机NORM发生 | 正文 |
| `36b_pc_builtin_mi_display.png` | 内置MI样本显示 | 附录，用于区分内置样本和生成波形 |
| `37_generated_sttc_classification.png` | 生成STTC分类一致 | 正文 |
| `38_csv_output.png` | CSV时间和十二导联 | 正文 |
| `38a_csv_save_dialog.png` | CSV保存对话框 | 可省略或附录 |

`make_report_figures.py` 是生成原理图和统计图的脚本，不作为图片插入报告。
