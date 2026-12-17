"""MathText equations and live parameters derived from the actual ECG model.

No external LaTeX installation is needed. Keep the continuous model separate
from the sequential Euler-Maruyama discretisation used by the implementation.
"""
from __future__ import annotations

from .ito_ecgsyn import ECGGenerator, GeneratorConfig, LABEL_BITS


def parameter_rows(config: GeneratorConfig) -> list[tuple[str, str]]:
    model = ECGGenerator(config)
    label = next(name for name, mask in LABEL_BITS.items() if mask == config.label_mask)
    q = config.noise
    rows: list[tuple[str, str]] = []

    def add(kind: str, *lines: str) -> None:
        rows.extend((kind, line) for line in lines)

    add("title", f"当前分类：{label}  ·  方程与实际参数")
    add("body", "参数来自当前电脑端模型；并非从芯片实时读回。",
        "旧固件或不同参数版本，需核对源码并重新烧录。")
    add("section", "1  时间、心率与状态变量")
    add("math", rf"$f_s={config.sampling_rate_hz}\ \mathrm{{Hz}},\quad \Delta t=1/f_s={model.dt:.2f}\ \mathrm{{s}}$",
        rf"$h={config.heart_rate_bpm:g}\ \mathrm{{bpm}},\quad \omega=2\pi h/60={model.omega:.6f}\ \mathrm{{rad/s}}$",
        rf"$q={q:.4f},\quad \mathrm{{seed}}={config.seed}$")
    add("body", "X、Y：节律振荡器状态；Z：心电形态状态。",
        "B：随机基线；G：随机增益；q：无量纲噪声控制量。")
    add("math", r"$X_0=-1,\ Y_0=Z_0=B_0=0,\ G_0=1$")
    add("section", "2  连续时间 Itô 随机微分方程")
    add("math", r"$r=\max\!\left(\sqrt{X^2+Y^2},10^{-6}\right),\quad \alpha=1-r$",
        r"$\mathrm{d}X=(\alpha X-\omega Y)\,\mathrm{d}t-\sigma_\theta Y\,\mathrm{d}W_\theta$",
        r"$\mathrm{d}Y=(\alpha Y+\omega X)\,\mathrm{d}t+\sigma_\theta X\,\mathrm{d}W_\theta$",
        r"$\mathrm{d}B=-\kappa_B B\,\mathrm{d}t+\sigma_B\,\mathrm{d}W_B$",
        r"$\mathrm{d}G=\kappa_G(1-G)\,\mathrm{d}t+\sigma_G\,\mathrm{d}W_G$",
        r"$\mathrm{d}Z=[F(\theta)-Z+R(t)-B]\,\mathrm{d}t+\sigma_Z\,\mathrm{d}W_Z$")
    add("body", "W 是标准维纳过程；X、Y 共用 Wθ。",
        "Wθ、WB、WG、WZ 相互独立；−Z 使形态状态回归。")
    add("math", r"$\kappa_B=0.35\ \mathrm{s}^{-1},\quad \kappa_G=0.50\ \mathrm{s}^{-1}$",
        r"$R(t)=0.025\sin(2\pi\cdot0.25t)$")
    add("body", "R(t)：呼吸扰动，频率为 0.25 Hz；状态采用内部标度。")
    add("section", "3  扩散系数（随 q 实时更新）")
    add("math", rf"$\sigma_\theta=0.018q={0.018*q:.6f}$",
        rf"$\sigma_B=0.006q={0.006*q:.6f}$",
        rf"$\sigma_G=0.012q={0.012*q:.6f}$",
        rf"$\sigma_Z=0.012q={0.012*q:.6f}$")
    add("body", "扩散系数的量纲为相应状态标度 / √s。",
        "板端 q 按千分位传输；窗口显示量化后的实际使用值。")
    add("section", "4  P–QRS–T 及 ST 形态函数")
    add("math", r"$\theta=\operatorname{atan2}(Y,X)$",
        r"$\delta_i=\operatorname{wrap}_{[-\pi,\pi]}(\theta-\theta_i)$",
        r"$F(\theta)=-\sum_{i\in\mathcal{I}}a_i\delta_i\exp\!\left(-\frac{\delta_i^2}{2b_i^2}\right)$",
        r"$\mathcal{I}=\{P,Q,R,S,T,ST\}$")
    add("body", "ai：形态驱动系数，不是各波的峰值电压。",
        "bi：角宽度（rad）；θi：中心相位（rad）。")
    add("table_header", r"分量               $a_i$                 $b_i$ / rad             $\theta_i$ / rad")
    for name, a, b, phase in zip(("P", "Q", "R", "S", "T", "ST"),
                                 model.amplitude, model.width, model.phase):
        # Fixed-position table columns are rendered separately, not via spaces.
        add("table", f"{name}|{float(a):.6f}|{float(b):.6f}|{float(phase):.6f}")
    add("body", "ST 是额外形态分量；当前分类对应一套形态参数。")
    add("section", "5  数值积分：Euler–Maruyama")
    add("math", r"$\Delta W_{j,n}=\sqrt{\Delta t}\,\xi_{j,n},\quad \xi_{j,n}\approx\mathcal{N}(0,1)$",
        r"$U_{n+1}\approx U_n+f(U_n,t_n)\Delta t+g(U_n,t_n)\Delta W_n$")
    add("body", "U=(X,Y,B,G,Z)。程序顺序更新，不是精确解析积分：",
        "先更新 X、Y，再求 θn+1；更新 B、G 后推进 Z。")
    add("math", r"$Z_{n+1}=Z_n+[F(\theta_{n+1})-Z_n+R(t_n)-B_{n+1}]\Delta t$",
        r"$\quad+\sigma_Z\sqrt{\Delta t}\,\xi_{Z,n}$")
    add("body", "随机数实现：12 个均匀随机数之和减 6，近似正态。",
        "固定种子可复现；q=0 时退化为确定性差分更新。")
    add("section", "6  十二导联投影与输出")
    add("math", r"$u_n=20(Z_nG_n+B_n),\quad v_n=(Z_n-Z_{n-1})/\Delta t$")
    if config.label_mask == LABEL_BITS["STTC"]:
        add("math", r"$I_n=0.951896u_n+0.083468v_n$",
            r"$II_n=1.145388u_n-0.045460v_n$")
        slopes = (0.020000, 0.001866, 0.028150, 0.007564, 0.009364, 0.064827)
    else:
        add("math", r"$I_n=0.78u_n+0.06v_n$", r"$II_n=u_n-0.04v_n$")
        slopes = tuple((index - 2.5) * 0.025 for index in range(6))
    add("math", r"$III=II-I,\quad aVR=-(I+II)/2$",
        r"$aVL=I-II/2,\quad aVF=II-I/2$",
        r"$V_{k,n}=c_k u_n+d_k v_n,\quad k=1,\ldots,6$")
    add("table_header", r"导联               $c_k$                 $d_k$                    ")
    for index, (c, d) in enumerate(zip(model.chest, slopes), start=1):
        add("table", f"V{index}|{float(c):.6f}|{d:.6f}|")
    add("body", "投影系数包含经验尺度换算，输出按 mV 显示。",
        "STM32 另执行 ±5 mV 限幅、1 μV 整数量化；",
        "电脑本地参考波形保留浮点值，不执行该限幅量化。")
    add("section", "7  适用范围")
    add("body", "这是分类条件控制的教学模型，不是病理真实性证明。",
        "AI 根据最高概率给出分类，生成目标不参与预测。",
        "STTC 有分类器辅助调参；其他分类仍需分别验证。")
    return rows


def render_parameter_figure(config: GeneratorConfig, figure=None):
    """Return a scrollable-width figure with true subscripts/fractions/sums."""
    from matplotlib import rc_context
    from matplotlib.figure import Figure

    rows = parameter_rows(config)
    heights = {"title": 42, "section": 42, "math": 48, "body": 26,
               "table_header": 36, "table": 30}
    total = sum(heights[kind] for kind, _ in rows) + 30
    if figure is None:
        figure = Figure(dpi=100)
    figure.clear()
    figure.set_size_inches(6.3, total / 100, forward=False)
    figure.set_facecolor("#FFFFFF")
    top = 16
    with rc_context({"mathtext.fontset": "stix", "text.usetex": False}):
        for kind, value in rows:
            y = 1 - top / total
            style = dict(va="top", color="#172B4D", fontfamily="Microsoft YaHei")
            if kind == "table":
                for x, cell in zip((0.05, 0.24, 0.48, 0.72), value.split("|")):
                    figure.text(x, y, cell, fontsize=11, **style)
            elif kind == "table_header":
                # Explicit columns avoid font-dependent spacing of table headers.
                labels = ("分量", "$a_i$", "$b_i$ / rad", r"$\theta_i$ / rad")
                if "c_k" in value:
                    labels = ("导联", "$c_k$", "$d_k$", "")
                for x, cell in zip((0.05, 0.24, 0.48, 0.72), labels):
                    figure.text(x, y, cell, fontsize=11, **style)
            else:
                size = 13 if kind in ("title", "math") else 11
                bold = "bold" if kind in ("title", "section") else "normal"
                figure.text(0.04, y, value, fontsize=size, fontweight=bold, **style)
            top += heights[kind]
    return figure


def render_compact_equations(config: GeneratorConfig, figure=None):
    """Compact scrollable mathematics for the screenshot-style side panel."""
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    if figure is None:
        figure = Figure(dpi=90)
    figure.clear()
    figure.set_size_inches(5.8, 8.5, forward=False)
    figure.set_facecolor("white")
    equations = [
        r"$\alpha=1-\max(\sqrt{X^2+Y^2},10^{-6}),\quad\omega=2\pi h/60$",
        r"$\mathrm{d}X=(\alpha X-\omega Y)\mathrm{d}t-\sigma_\theta Y\mathrm{d}W_\theta$",
        r"$\mathrm{d}Y=(\alpha Y+\omega X)\mathrm{d}t+\sigma_\theta X\mathrm{d}W_\theta$",
        r"$\mathrm{d}B=-0.35B\mathrm{d}t+\sigma_B\mathrm{d}W_B$",
        r"$\mathrm{d}G=0.5(1-G)\mathrm{d}t+\sigma_G\mathrm{d}W_G$",
        r"$\mathrm{d}Z=[F(\theta)-Z+R(t)-B]\mathrm{d}t+\sigma_Z\mathrm{d}W_Z$",
        r"$F(\theta)=-\sum_i a_i\delta_i\exp[-\delta_i^2/(2b_i^2)]$",
        r"$\delta_i=\operatorname{wrap}_{[-\pi,\pi]}(\theta-\theta_i),\quad\theta=\operatorname{atan2}(Y,X)$",
        r"$\Delta W_n=\sqrt{\Delta t}\,\xi_n,\quad\xi_n\approx\mathcal{N}(0,1)$",
        r"$U_{n+1}\approx U_n+f(U_n)\Delta t+g(U_n)\Delta W_n$",
        "优化目标：增加目标概率优势，同时限制形态偏移。",
        r"$J(\eta)=\frac{1}{M}\sum_{m=1}^{M}[p_y-\max_{j\ne y}p_j-0.1D_m]-0.05R_\eta$",
        r"$D_m=\frac{\|s_\eta-s_0\|_2}{\|s_0\|_2},\quad R_\eta=\frac{1}{8}\sum_{l=1}^{8}\left(\frac{\eta_l-\eta_{0,l}}{u_l-\ell_l}\right)^2$",
        "η：8个形态调整量；搜索结束后使用不同条件复核。",
        "工程幅值和形态约束，不等于临床真实性证明。",
    ]
    with rc_context({"mathtext.fontset": "stix", "text.usetex": False}):
        for i, line in enumerate(equations):
            figure.text(.035, .975-i*.063, line, va="top", fontsize=11,
                        fontfamily="Microsoft YaHei", color="#16324A")
    return figure
