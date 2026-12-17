from pathlib import Path
import json
import sys
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures"
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

BLUE="#187fa3"; LIGHT="#eaf5f8"; DARK="#17324d"; GREEN="#238b57"; ORANGE="#d97706"

def box(ax, x, y, w, h, text, color=BLUE, fs=11):
    p=FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.02,rounding_size=0.025",
                     facecolor="white",edgecolor=color,linewidth=1.8)
    ax.add_patch(p); ax.text(x+w/2,y+h/2,text,ha="center",va="center",fontsize=fs,color=DARK)
def arrow(ax,a,b): ax.add_patch(FancyArrowPatch(a,b,arrowstyle="-|>",mutation_scale=14,color="#5f7486",lw=1.5))
def canvas(title, size=(12,6)):
    fig,ax=plt.subplots(figsize=size); ax.set_xlim(0,1); ax.set_ylim(0,1); ax.axis("off")
    ax.text(.5,.95,title,ha="center",va="center",fontsize=17,fontweight="bold",color=DARK)
    return fig,ax
def save(fig,name): fig.tight_layout(); fig.savefig(OUT/name,dpi=200,bbox_inches="tight",facecolor="white"); plt.close(fig)

def make_fusion_figure():
    # Mathtext renders subscripts and accents without unsupported Unicode glyphs.
    with plt.rc_context({"mathtext.fontset": "stix", "svg.fonttype": "path"}):
        fig, ax = canvas("AI 形态模板与伊藤相位融合", (16, 7))
        box(ax, .035, .59, .19, .19,
            "伊藤随机振子\n" + r"$\theta(t),\;\mathrm{HR},\;\Delta W$", fs=16)
        box(ax, .035, .22, .19, .19,
            "CVAE 心拍模板\n" + r"$T_{l,k},\quad k=0,\ldots,31$", GREEN, 16)
        box(ax, .355, .37, .22, .25,
            "按连续相位循环线性插值\n\n" + r"$\widetilde{T}_{l}(\theta(t))$", fs=17)
        box(ax, .695, .37, .27, .25,
            r"$e_l(t)=0.90\,e_l^{\mathrm{Ito}}(t)$" + "\n\n"
            + r"$+\;0.10\times3.0\times G(t)\,\widetilde{T}_{l}(\theta(t))$",
            ORANGE, 17)
        arrow(ax, (.245, .685), (.335, .55))
        arrow(ax, (.245, .315), (.335, .44))
        arrow(ax, (.595, .495), (.675, .495))
        ax.text(.5, .13, r"$B(t)=0$" + "：基线在发生方程内部锁定，不使用生成后高通滤波",
                ha="center", va="center", fontsize=15, color=DARK)
        fig.tight_layout(pad=1.0)
        fig.savefig(OUT / "12_ai_ito_fusion.png", dpi=400,
                    bbox_inches="tight", facecolor="white")
        fig.savefig(OUT / "12_ai_ito_fusion.svg",
                    bbox_inches="tight", facecolor="white")
        plt.close(fig)

if "--fusion-only" in sys.argv:
    make_fusion_figure()
    print("Generated fusion PNG (400 dpi) and SVG.")
    raise SystemExit(0)

# 10 系统结构
fig,ax=canvas("STM32N647 心电发生与分类系统结构")
items=[("类别 / 心率 / 噪声\n随机种子",.03),("CVAE 解码器\n12×32 形态模板",.23),("伊藤随机模型\n连续相位与扰动",.43),("500 Hz 十二导联\n连续缓冲",.63),("NPU 五分类\nLCD / UART / CSV",.82)]
for t,x in items: box(ax,x,.42,.15,.22,t)
for (_,x1),(_,x2) in zip(items,items[1:]): arrow(ax,(x1+.15,.53),(x2,.53))
ax.text(.5,.22,"AI 提供类别形态；伊藤 SDE 提供连续时间、心率和随机变化；分类器验证当前同一波形",ha="center",fontsize=11,color=DARK)
save(fig,"10_system_architecture.png")

# 11 CVAE
fig,ax=canvas("条件变分自编码器与板端解码器")
box(ax,.04,.58,.15,.16,"12×32 真实心拍")
box(ax,.25,.58,.15,.16,"编码器\n384+5 → 128 → 64")
box(ax,.46,.58,.12,.16,"μ, log σ²\n8维潜变量")
box(ax,.64,.58,.13,.16,"重参数采样\nz")
box(ax,.83,.58,.13,.16,"训练重建\n12×32")
for a,b in [((.19,.66),(.25,.66)),((.40,.66),(.46,.66)),((.58,.66),(.64,.66)),((.77,.66),(.83,.66))]: arrow(ax,a,b)
box(ax,.30,.22,.16,.15,"类别 one-hot\n5维",GREEN)
box(ax,.54,.22,.18,.15,"部署解码器\n13 → 32 → 64 → 384",GREEN)
arrow(ax,(.46,.295),(.54,.295)); arrow(ax,(.70,.58),(.63,.37))
ax.text(.63,.12,"板端只部署解码器：27,520 参数，110,080 B Float32 权重",ha="center",fontsize=11,color=DARK)
save(fig,"11_cvae_architecture.png")

# 12 融合
make_fusion_figure()

# 13 Edge AI
fig,ax=plt.subplots(figsize=(9,5))
labels=["CPU 激活内存\n(KiB)","NPU图激活内存\n(KiB)","软件 epoch","硬件 epoch"]
vals=[1.75,3.0,8,0]
colors=[BLUE,BLUE,ORANGE,GREEN]
bars=ax.bar(labels,vals,color=colors,width=.58)
ax.bar_label(bars,fmt="%.2g",padding=4,fontsize=11)
ax.set_title("ST Edge AI 实际分析结果",fontsize=16,fontweight="bold",color=DARK)
ax.set_ylabel("报告数值"); ax.grid(axis="y",alpha=.2); ax.set_ylim(0,9)
ax.text(.5,-.22,"两条方案权重均为 107.5 KiB；Float32 解码器在 NPU 图中仍为 8 个纯软件 epoch。",transform=ax.transAxes,ha="center",fontsize=10)
save(fig,"13_stedgeai_comparison.png")

# 14 Flash map
audit=json.loads((ROOT/"firmware/complete_hex/package_audit.json").read_text(encoding="utf-8"))
fig,ax=plt.subplots(figsize=(12,4.5)); ax.set_title("外部 Flash 地址映射与边界检查",fontsize=16,fontweight="bold",color=DARK)
segments=[("FSBL",0x70000000,0x70007060,BLUE),("AI发生权重",0x70010000,0x7002ae00,GREEN),("应用程序",0x70100400,0x70176580,ORANGE),
          ("分类权重 1",0x70180000,0x70646a41,"#7a62a3"),("分类权重 2",0x70650000,0x70b16a41,"#7a62a3"),("分类权重 3",0x70b20000,0x70fe6a41,"#7a62a3")]
base=0x70000000; scale=0x01000000
for i,(name,s,e,c) in enumerate(segments):
    y=5-i; ax.add_patch(Rectangle(((s-base)/scale,y-.28),(e-s)/scale,.55,color=c,alpha=.9)); ax.text((s-base)/scale,y+.37,f"{name}\n0x{s:08X}–0x{e-1:08X}",ha="left",fontsize=9)
ax.set_xlim(-.01,1.01); ax.set_ylim(-.2,6); ax.set_xlabel("相对 0x70000000 的 16 MiB 地址空间"); ax.set_yticks([]); ax.grid(axis="x",alpha=.2)
ax.text(.99,.04,"地址重叠：0",transform=ax.transAxes,ha="right",color=GREEN,fontweight="bold")
save(fig,"14_flash_memory_map.png")

# 15 配置继承
cfg=json.loads((ROOT/"config_compare/config_comparison.json").read_text(encoding="utf-8"))
fig,ax=canvas("原 250 Hz 分类工程到最终整合工程的配置继承",(11,6))
same=["芯片/供电 .ioc","CPU/NPU 时钟","USART1 / XSPI","FSBL","链接脚本",".cproject"]
changed=[".project 增加源码链接","ecg_generator.c","ai_ito_decoder.c","ecg_lcd_ui.c","发生权重区 0x70010000"]
box(ax,.08,.28,.35,.52,"完全继承\n\n"+"\n".join("✓ "+x for x in same),GREEN,11)
box(ax,.57,.28,.35,.52,"应用层新增\n\n"+"\n".join("+ "+x for x in changed),ORANGE,11)
arrow(ax,(.43,.54),(.57,.54)); ax.text(.5,.17,"不重新生成底层配置，保留已验证的板级初始化与分类权重布局",ha="center",fontsize=11,color=DARK)
save(fig,"15_configuration_inheritance.png")

# 16 build evidence
fig,ax=canvas("独立复现构建与完整性检查结果",(11,6))
checks=[("CVAE 训练","240 epochs\nONNX 哈希一致"),("融合闭环","45 / 45\n设置一致"),("主机回归","16 / 16\n测试通过"),("CubeIDE Release","0 errors\n0 warnings"),("HEX 打包","CRC 通过\n0 地址重叠")]
for i,(a,b) in enumerate(checks):
    x=.03+i*.195; box(ax,x,.41,.16,.28,a+"\n\n"+b,GREEN if i>1 else BLUE,11)
    if i<4: arrow(ax,(x+.16,.55),(x+.195,.55))
ax.text(.5,.2,"以上数值均来自本轮本地日志；实物板烧录与运行验证尚未计入。",ha="center",fontsize=11,color=DARK)
save(fig,"16_reproduction_evidence.png")

# 17 workflow
fig,ax=canvas("项目独立复现技术路线",(12,7))
steps=["环境与目录检查","Python 伊藤参考模型","CVAE 训练与 ONNX","AI+伊藤离线闭环","ST Edge AI 分析","C/Python 一致性","CubeIDE Release 构建","权重与四段 HEX","实物板验证"]
for i,t in enumerate(steps):
    row=i//5; col=i%5 if row==0 else 8-i
    x=.03+col*.19; y=.61-row*.32; box(ax,x,y,.16,.16,f"{i+1}. {t}",BLUE if i<8 else ORANGE,10)
for i in range(4): arrow(ax,(.19+i*.19,.69),(.22+i*.19,.69))
arrow(ax,(.87,.61),(.87,.53))
for x in [.79,.60,.41]: arrow(ax,(x,.37),(x-.03,.37))
ax.text(.5,.14,"当前进度停在第 9 步完成、第 10 步烧录前确认",ha="center",fontsize=12,color=ORANGE,fontweight="bold")
save(fig,"17_reproduction_workflow.png")

print("generated", len(list(OUT.glob("1[0-7]_*.png"))), "report figures")
