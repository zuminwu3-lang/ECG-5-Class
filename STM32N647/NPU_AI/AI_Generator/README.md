# AI+伊藤发生器说明

## 结构

发生器不是把分类网络反向运行。它包含一个单独训练的条件 VAE 解码器和原伊藤相位系统：

\[
\mathbf h_1=\operatorname{ReLU}(W_1[\mathbf c;\boldsymbol\xi]+b_1),\quad
\mathbf h_2=\operatorname{ReLU}(W_2\mathbf h_1+b_2),\quad
\mathbf T=W_3\mathbf h_2+b_3 .
\]

其中，\(\mathbf c\) 是 NORM/MI/STTC/CD/HYP 的 one-hot 条件，\(\boldsymbol\xi\in\mathbb R^8\) 是由随机种子确定的潜变量，\(\mathbf T\in\mathbb R^{12\times32}\) 是十二导联的单心拍相位模板。网络共有 27,520 个训练参数。

连续相位由 Euler–Maruyama 离散的伊藤系统产生：

\[
\begin{aligned}
dX_t&=(\alpha X_t-\omega Y_t)dt-\sigma_\phi Y_t\,dW_t^{(\phi)},\\
dY_t&=(\alpha Y_t+\omega X_t)dt+\sigma_\phi X_t\,dW_t^{(\phi)},\\
\alpha&=1-\sqrt{X_t^2+Y_t^2},\qquad \theta_t=\operatorname{atan2}(Y_t,X_t).
\end{aligned}
\]

固件按 \(\theta_t\) 在模板中循环线性插值，再与已验证的伊藤形态混合：

\[
\mathbf e_t=0.90\,\mathbf e_t^{\mathrm{Ito}}+0.10\,G_t\,
\operatorname{Interp}(\mathbf T,\theta_t).
\]

基线状态在方程内固定为 \(B(t)=0\)，输出端不执行高通、去均值或其他生成后滤波。

## 文件

- `train_ai_ito_generator.py`：按记录划分训练/验证并训练条件 VAE。
- `export_firmware_weights.py`：将解码器权重导出到安全空闲地址 `0x70010000` 的独立 HEX。
- `evaluate_hybrid.py`：调用同一份 C 发生器、冻结 C 预处理与转换 ONNX 分类器做闭环核验。
- `Output/training_report.json`：训练规模、验证误差、ONNX 一致性和限制。
- `Output/hybrid_validation.json`：与比例选择分离的 45 条闭环结果。
- `STEdgeAI_CPU/`、`STEdgeAI_NPU/`：ST Edge AI 4.1 分析报告。

## 验证边界

训练数据是现有 128 条开发子集，单标签记录共 104 条，按记录而非心拍划分，避免同一记录跨训练和验证。数据量不足以证明临床级生成真实性，特别是 CD 和 HYP 样本较少。45/45 表示有限合成设置与冻结分类器的一致性，不是患者诊断准确率。
