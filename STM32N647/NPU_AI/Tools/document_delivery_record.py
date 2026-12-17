from pathlib import Path
import json,shutil,re,datetime
R=Path(r'D:/MyProject/college/ecg1');P=R/'N647_ECG250_BoardPreprocess';m=json.loads((P/'manifest.json').read_text());release=m['release'];report=json.loads((P/'Evidence/host_validation.json').read_text());audit=json.loads((P/'Evidence/package_audit.json').read_text())
def write(p,s):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s,encoding='utf-8')
f=P/'PC/ecg250_viewer.py';s=f.read_text().replace('PC preprocessing and INT8 transfer.','M55 raw500 preprocessing and NPU convolution inference.').replace("'sampling_rate_hz':100","'sampling_rate_hz':250,'raw_sampling_rate_hz':500");write(f,s)
for name in ['ecg100_link.py','ecg100_viewer.py','ecg100_simulator.py','pc_preprocess.py']:
 f=P/'PC'/name
 if f.exists():dest=P/'Evidence/unlinked_template_records'/(name+'.txt');dest.parent.mkdir(exist_ok=True);assert f.resolve().is_relative_to(P.resolve());f.rename(dest)
for source,target in [('n647250_build.py','build_native.py'),('n647250_validate.py','verify_host.py'),('n647250_pack.py','pack_release.py'),('n647250_restore_relu.py','restore_relu_record.py'),('n647250_docs.py','document_delivery_record.py')]:
 s=(Path(r'C:/Users/鱼/AppData/Local/Temp')/source).read_text(encoding='utf-8')
 if source in ['n647250_build.py','n647250_validate.py','n647250_pack.py']:s=s.replace("P=Path(r'D:/MyProject/college/ecg1/N647_ECG250_BoardPreprocess')","P=Path(__file__).resolve().parents[1]")
 write(P/'Tools'/target,s)
gen=Path(r'C:/Users/鱼/AppData/Local/Temp/n647250_generate_relu.py').read_text().replace("/Generated/","/Generated_relu/").replace("P=Path(r'D:/MyProject/college/ecg1/N647_ECG250_BoardPreprocess')","P=Path(__file__).resolve().parents[1]")
write(P/'Tools/generate_npu.py',gen)
write(P/'编译250Hz固件.cmd','@echo off\ncd /d "%~dp0"\n"..\\.venv\\Scripts\\python.exe" -X utf8 "Tools\\build_native.py"\nif errorlevel 1 pause\n')
readme=f'''# STM32N647 · 250 Hz板端预处理与NPU推理

更新：2026-10-29。独立固件身份 `N647_IT3_250_NPU_BOARDPP_V1`，协议 `E2BP/1`，串口 `921600 / 8N1 / 无流控`，DTR/RTS关闭。

十二导联原始500 Hz、10秒、mV float32波形由电脑上传；M55完成500→250 Hz重采样、原训练集统计量标准化和INT8量化，Neural-ART NPU执行InceptionTime seed42/43/44的卷积。M55执行辅助重排、补边、ReLU/量化软件段以及原QDQ分类尾部，三个独立sigmoid结果等权平均，保留五标签独立阈值。

当前完成原生编译、文件/内存审计和128条电脑检查；尚未烧录或验证物理NPU。100 Hz可用版本与原250 Hz CPU工程未修改。

| 操作 | 入口 |
|---|---|
| 首次烧录与测试 | [部署教程](部署教程.md) |
| 三份烧录文件 | [当前发布目录]({release}/) |
| 串口程序 | [打开250Hz板端预处理串口.cmd](打开250Hz板端预处理串口.cmd) |
| 编译 | [编译250Hz固件.cmd](编译250Hz固件.cmd) |
| 当前模型与参数 | [manifest.json](manifest.json) |
| 128条原始电脑证据 | [host_validation.json](Evidence/host_validation.json) |
| 文件与目标机器码审计 | [package_audit.json](Evidence/package_audit.json) |
| 转换问题与处理 | [转换核对记录](转换核对记录.md) |

本次结果：编译0错误0警告；128条、256次完整读回共7680000个INT8值一致；电脑真实C预处理/协议/尾部与优化ONNX替代参考最大概率差1.19209290e-7。128条转换候选相对原FP32平均概率差0.00302399、最大0.03292370，640项标签判断中1项变化。此为工程子集，不是完整折9或实板指标。

原250 Hz FP32在2146条筛选折9的宏F1为76.031%，不能移作当前INT8 NPU版本的成绩。当前候选128条宏P/R/F1为69.586%/90.112%/78.336%；同子集原FP32为69.420%/89.467%/77.996%，不可与完整折9直接混排。
'''
write(P/'README.md',readme)
write(P/'部署教程.md',f'''# 250 Hz板端预处理与NPU部署步骤

更新：2026-10-29。当前仅完成电脑检查与固件构建，实板启动、921600链路、M55预处理和NPU概率/速度均待测试。

## 1. 工程及处理合同

工程：`N647_ECG250_BoardPreprocess`；CubeIDE项目：`SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/STM32CubeIDE/Appli`；固件身份：`N647_IT3_250_NPU_BOARDPP_V1`。

- 输入：原始500 Hz，12导联×5000点，10秒，共240000 B，小端float32，单位mV，导联优先。
- M55预处理：原合同 `resample_poly(1,2,window=('kaiser',8.6),padtype='line')`；41抽头FIR及对齐由 `Model/preprocessing.json` 固定，保留line边界。然后按原训练集各导联均值/标准差做float32标准化，按scale=0.12093348056077957、zero=0、最近偶数舍入及[-128,127]饱和量化。
- 不添加100 Hz路线的双中值或带通滤波；预处理在主循环运行。
- 输入变为30000 B INT8后，三个冻结量化成员依次使用同一内部NPU工作区。每成员5个768点重叠窗口、有效核心合计2500点；40/20/10长卷积采用8相位重排，全部卷积进入NPU。
- CPU保留原QDQ全局平均、分类头、输出量化和各成员独立sigmoid，最后等权概率平均。阈值按NORM/MI/STTC/CD/HYP为0.44/0.35/0.48/0.72/0.66，实际读取manifest完整数值。

## 2. 连线与文件

1. 开发板稳定供电；ST-LINK通过SWD连接SWDIO、SWCLK、GND及目标电压参考，沿用已成功的100 Hz连线。串口使用板载USB UART/CH340连接电脑，不把USB Slave当作串口。
2. 关闭占用串口的其他助手。DTR/RTS均关闭，避免影响BOOT或RESET。
3. 文件仅使用本次 [{release}]({release}/) 中的三份HEX与同目录MX25 Loader；不混用100 Hz模型或旧失败NPU权重。

| 顺序 | 文件 | 地址 |
|---|---|---|
| 01 | [01_FSBL_AI_MX25.hex]({release}/01_FSBL_AI_MX25.hex) | 0x70000000，原厂AI FSBL，与成功100 Hz V7相同 |
| 02 | [02_ECG250_BOARDPP_application.hex]({release}/02_ECG250_BOARDPP_application.hex) | 向量0x70100400，HEX自带地址 |
| 03 | [03_ECG250_NPU_weights.hex]({release}/03_ECG250_NPU_weights.hex) | 三段0x70180000 / 0x70650000 / 0x70B20000 |

三模型权重共15023811 B，最高结束0x70FE6A41，所有烧录数据位于前16 MiB，避免此前高地址混叠风险。HEX文件使用自带地址，不手填0x08000000。

## 3. CubeProgrammer烧录

1. 完全断电后设置B0接GND、B1接3.3V，进入Development boot；重新供电。
2. CubeProgrammer选择ST-LINK、SWD、AP1，沿用此前可连接的Normal模式；打开同目录 `MX25UM25645G_ATK-CNN647B_ExtMemLoader.stldr`。
3. 依次烧录01、02、03，每份均勾选“校验编程”；不勾选“在编程之前不进行闪存擦除”，首次整套烧录不要勾选“烧录后运行”。权重约15 MB，下载需要明显长于100 Hz。
4. 三份均完成下载及校验后断开Programmer连接，完全断开所有供电。B0、B1均改接GND，再上电；采用完整断电启动，不以RESET替代。
5. 应用初始执行15 MB权重CRC时红灯可能暂亮；成功进入接收循环后DS0红灯灭、DS1绿灯闪烁。计算期间红灯亮、绿灯可能暂停，完成后恢复。首次上电先等待初始化完成再连接。

## 4. 串口与验收

1. 运行 [打开250Hz板端预处理串口.cmd](打开250Hz板端预处理串口.cmd)，选择实际CH340端口，例如COM12。
2. 本版固定921600、8N1、无流控。界面已设置该速率，与100 Hz版本115200不同；若连接失败，不在串口助手中随意改参数代替固件配置。
3. 连接后核对固件身份 `N647_IT3_250_NPU_BOARDPP_V1`、`model_status=0`、CPU800 MHz及协议E2BP。不能用旧E1BP/E1VN/E25C窗口。
4. 从样本索引0（ECG8）开始，点击“仅验证板端预处理”。应显示原始波形CRC一致、30000个INT8完整读回逐值一致、量化CRC一致；记录实板预处理时间。
5. 通过后点击“发送并分类”，先与界面“电脑NPU转换图参考”比较五个概率及阈值判断，再查看“原FP32集成参考”列了解转换损失。
6. 复测索引2、21及其他不同记录；这些编号仅为250 Hz样本包索引，不能沿用100 Hz包的ECG ID对应关系。至少完成多次完全断电启动、重复同一样本和连续不同样本测试。
7. 若CRC或逐值读回不同，应先停止分类并检查链路/预处理；若输入一致而概率有偏差，应保存日志继续核查NPU输出与缓存。记录保存在 `Evidence/serial_sessions/`，只有 `mode=physical_serial` 才属于实板观察。

240000 B在921600、8N1下纯数据理论上传2.60秒，另有235个数据块的帧头、CRC、ACK与USB调度。完整30000 B读回又至少约0.326秒。上述为理论线路时间，实际速率稳定性与板端耗时尚未实测；电脑模拟显示的2 ms/297 ms等不是M55/NPU耗时。

## 5. 配置和资源核查

成功100 Hz V7/板端预处理版的main、SystemInit、MSP和中断源码保持原字节，13处52条DSB修改保留；AI FSBL、SDK10.2.1运行库及CPU800/NPU1000 MHz配置沿用成功路线。应用初始化后仅将USART1切为921600。

三模型生成代码和权重独立保存，NPU工作区每成员983040 B、位于内部NPU SRAM，顺序复用，不使用HyperRAM激活区。原始240000 B、INT8 30000 B及协议缓冲均在内部CPU SRAM，BSS结束0x34043DD0，栈保留从0x341FF800起，与NPU区不重叠。

GCC保留 `-ffp-contract=off -fno-fast-math`；额外 `LL_ATON_DBG_BUFFER_INFO_EXCLUDED=1` 仅去掉不参与推理的缓冲调试元数据，应用从ROM溢出修正为可放入0x70100400–0x70180000。板级启动配置、网络参数与权重未因此改变。缓存清理/失效、输入拷贝比较、强NPU IRQ均已核对。

构建入口 [编译250Hz固件.cmd](编译250Hz固件.cmd)；电脑检查 `Tools/verify_host.py`，文件打包 `Tools/pack_release.py`，后者写入新的时间戳发布目录。脚本中的本机IDE/GCC路径与当前安装绑定。所有 `*_record.py` 仅为本次操作追溯材料，不作为自动重建入口。

## 6. 已验证与未验证

- CubeIDE原生编译0错误0警告；最终ELF向量、三个NPU接口、调用、Flash区间、SRAM及输入输出资源检查通过。
- 128条实际C预处理/协议、256次30000 B读回共7680000值一致；实际C尾部与优化ONNX参考最大差1.19209290e-7；11类异常处理通过。输入为冻结缓存原始500 Hz，原样本raw250还原误差最大4.77e-7 mV，但两者量化输入逐值相同。
- 128条相对原FP32平均/最大概率差0.00302399/0.03292370，640项标签判断变化1项；不称无损迁移，不替代完整折9或实板指标。
- 重叠窗口与相位重排在实数运算上等价，但浮点QDQ卷积累加顺序会改变量化舍入，4条特征对照存在非零误差，详见原始验证JSON；不宣称特征逐值相等。
- 当前没有连接、复位、擦除或烧录开发板。实际启动、921600稳定性、M55预处理一致性、编译NPU概率和耗时、完整128条板测及长期稳定性均待验收。
''')
write(P/'转换核对记录.md','''# 250 Hz NPU转换核对记录

2026-10-29。三成员均从现有250 Hz百分位99.99冻结INT8 QDQ模型导出；没有重训、重校准或搜索阈值，保留源模型SHA和训练校准清单。

1. 原40/20/10点长卷积需要8相位重排，输入采用5个768点重叠窗口；仍由NPU执行全部卷积。初始未补足QDQ边界的图在编译器中浮点展开，超出可分配内存；失败日志保留在 `Evidence/generation_raw_phase_failed_seed42`。
2. 增加显式QDQ边界后可生成NPU代码，但默认优化图在首个Concat与下一卷积之间丢失了源图依赖饱和范围实现的ReLU截断。源图Concat之后存在zero=-128的Quantize/Dequantize边界，优化图中缺失该边界，下一卷积直接接Concat；首模块卷积权重与偏置未变、卷积输出匹配，而下一模块开始显著偏离。样本ECG8的三模型NORM概率由原量化约0.925变为默认优化约0.262。对应图和日志保留在 `Model/seed*/Generated`、`Evidence/generation_seed*`，不是交付入口。
3. 关闭ONNX优化的受控尝试在工具中出现 `INTERNAL ERROR: groups_0_0_bottleneck_bias`，日志保留在 `Evidence/generation_noopt_seed42`，未采用。
4. 在8处名为Relu且zero=-128的量化边界前补回显式ReLU。INT8饱和量化的下限在这些位置恰好代表实数0，因此该改写保留原截断语义及冻结量化参数。生成的最终图为 `phase_relu.onnx`，目标代码/权重为 `Generated_relu`。转换后首个成员概率恢复接近原量化图，128条全流程电脑检查已通过，最终量化差异仍单独记录。
5. 最终图除Transpose/Pad外还含DequantizeLinear、Relu、QuantizeLinear软件段；全部卷积均映射为硬件段。M55还执行原QDQ全局平均/分类尾部和概率集成；不能表述为所有操作都在NPU上完成。

本结论属于电脑图转换的受控对照。没有将这些现象认定为历史所有NPU不亮灯的唯一原因，也没有取得新250 Hz固件的物理NPU输出。
''')
entry='2026-10-29 按要求建立独立[N647_ECG250_BoardPreprocess](N647_ECG250_BoardPreprocess/README.md)：原始500 Hz float32上传240000 B，M55按冻结合同重采样至250 Hz并标准化/INT8量化；seed42/43/44 NPU全部卷积、CPU辅助重排/量化/ReLU及原QDQ分类尾部，概率等权集成。保留成功V7的main/SystemInit/MSP/中断及DSB、AI FSBL，内部983040 B NPU工作区顺序复用，三权重总15023811 B位于前16 MiB。转换时发现默认优化图遗漏隐式ReLU量化截断导致明显偏差，补回8处等价显式ReLU后通过128条电脑核对，失败记录保留。编译0错误0警告；实际C预处理/协议/尾部及优化ONNX替代，256次完整读回共7680000值一致，最大概率差1.19209290e-7，11类异常通过；相对原FP32平均/最大差0.00302399/0.03292370，640项标签变化1项，仅128条工程子集。关闭调试缓冲元数据后应用适配ROM低地址；E2BP协议921600。三份HEX见N647_ECG250_BoardPreprocess/'+release+'。GUI无硬件启动与模拟通过；旧100/250 CPU保护哈希不变。尚未连接或操作开发板；M55/NPU实测、921600稳定性、完整折9和长期验收未完成。'
for name in ['PROJECT_STATUS.md','EXPERIMENTS.md']:
 f=R/name;write(f,f.read_text().rstrip()+'\n\n'+entry+'\n')
f=R/'md/README.md';s=f.read_text();needle='| 250 Hz三模型INT8 CPU独立版';i=s.index(needle);s=s[:i]+'| 250 Hz板端500→250 Hz预处理与NPU三模型：新候选待实板 | [250 Hz板端预处理NPU](../N647_ECG250_BoardPreprocess/README.md) |\n'+s[i:];write(f,s)
f=R/'项目分类/N647_250Hz/README.md';s=f.read_text();write(f,s.replace('\n\n','\n\n- [板端预处理与NPU三模型候选](../../N647_ECG250_BoardPreprocess/README.md)：2026-10-29完成编译及128条电脑检查，921600，尚未实板。\n',1))
f=R/'md/各模型整体与逐类指标总表.md';s=f.read_text();needle='- 折9已反复参与模型和阈值选择，属于开发验证；上述指标均不等于全量实板测试结果。';s=s.replace(needle,'- 2026-10-29新增 [250 Hz板端预处理与NPU候选](../N647_ECG250_BoardPreprocess/README.md)：128条电脑工程子集宏P/R/F1为69.586%/90.112%/78.336%，原FP32同子集为69.420%/89.467%/77.996%；相对原FP32平均/最大概率差0.00302399/0.03292370，640项标签判定变化1项。此为独立候选，尚未上板，不替代上表2146条FP32源模型指标。原始证据见 [host_validation.json](../N647_ECG250_BoardPreprocess/Evidence/host_validation.json)。\n'+needle,1);write(f,s)
diagnosis=dict(implicit_relu_optimization_failure_recorded=True,noopt_internal_error_recorded=True,explicit_relu_nodes_per_member=8,final_generation_directory='Model/seed*/Generated_relu',physical_board_validated=False)
write(P/'Evidence/conversion_diagnosis.json',json.dumps(diagnosis,indent=2))
print('Documentation, classification and experiment records updated:',release)
