# Neon100G

Neon100G 开发面向 AUV1302 四路 40 GSa/s ADC 的 31.25 GBd 双偏振 QPSK 实时接收机。目标是在 XCVU13P 上以 312.5 MHz 运行，开启软判决纠错和 CRC 后，在 FPGA 业务接口持续交付至少 100.000 Gb/s。

当前代码从分数采样调度和 2×2 均衡开始。每个均衡计算组每拍接收每偏振 16 个新的半符号采样，输出 8 个新的双偏振符号。32 点频域重叠保留和 7 抽头时域 FIR 使用相同的输入、采样时刻和输出位宽。定点 Python 模型、独立时域卷积及 XSim 测试向量检查两者的数值和流水线。首个软判决乘积码有独立的软件编解码。整板集成、在线系数更新、软译码 RTL 和光学验收属于后续阶段。

## 工作点

| 项目 | 数值 |
|---|---|
| 四路输入 / 符号速率 | 4 × 40 GSa/s，31.25 GBd，32/25 原始采样/符号 |
| 正常 / 追赶服务量 | 100 / 112 双偏振符号/拍 |
| 毛速率 | 125.000 Gb/s |
| 候选软码预算 | 3.7% 非 FEC 开销、综合码率 0.867 时，理论净率为 104.365125 Gb/s |
| 目标器件 | `xcvu13p-flga2577-2-i`，四个 SLR，总计 1,728,000 LUT、12,288 DSP48E2 |
| 验证工具 | Python 3.11 及 Vivado 2019.1 |

## 首轮结果

Vivado 2019.1 XSim 已对 4 组复系数、流式突发及有效间隔进行逐字核对。时域和频域两路各输出 399 个有效块、3,192 个双偏振符号，定点输出与各自参考逐位一致。频域结果对独立 16 抽头时域卷积的最大分量差为 1 个输出 LSB。ADC 采样调度遍历全部 25 个余数相位。

在新入样本当拍可读的条件下，读调度 RTL 停 64 / 120 拍后，分别用 534 / 1,000 拍清空积压。停 64 拍的最后一拍只取 104 个符号。XSim 用 256 个原始拍的 FIFO 水位模型检验了 1,000 轮停 64、运行 576 拍，丢拍和最终积压均为 0。停 64、运行 256 拍的过载对照丢 33,055 个原始拍。物理存储银行的端口带宽仍须独立验证。[均衡组 XSim](results/groups-xsim.json) · [调度 RTL XSim](results/fifo-grant-xsim.json) · [样本守恒计数](results/service-model.json)

软件积码候选把 17 个整数码字恰好装入 7 帧，每帧交付 3,524 字节，理论净率 104.285038 Gb/s。三档短 AWGN 用例实得前置硬判 BER 1.2828%、1.5262% 和 1.6273%，分别交付 7/7、5/7 和 3/7 帧。[整数帧预算](results/tpc-software.json) · [软码对照](results/tpc-awgn.json)

另一路回归从合成的均衡后 I/Q 开始，实际采集 XSim 四位 LLR 解映射器的输出，再交给软件积码译码。228,480 个软判值和独立参考逐位吻合。按 LLR 符号硬判有 3,374 位错，译码后七帧的 CRC、帧号和全部 197,344 个应用位均正确。[XSim 捕获与软件译码实绩](results/llr-xsim-tpc.json)

## 运行

从仓库根目录执行。Python 模型和向量生成使用标准库。Vivado 默认安装路径为 `C:/Xilinx/Vivado/2019.1/bin`，可通过 `--bin` 指定工具目录。原生工具在单独的临时工程中运行，日志和向量保存在 `build/`。

```powershell
python tools/regression.py
python tools/check_tpc.py
python tools/tpc_channel.py
python tools/soft_link.py
python tools/check_mapping.py
python tools/ooc.py td7 fde32
python tools/routed_checks.py td7 fde32
python tools/probe_jtag.py
```

`soft_link.py` 把原生 XSim 导出的逐拍软判值送入软件译码器。`check_mapping.py` 核对单个复乘器的 DSP48E2 数量。`ooc.py` 对两种计算组在相同 SLR 和周期下独立布局布线，随后 `routed_checks.py` 打开各自的已布线检查点，另查寄存器间的建立与保持时间。最后一条使用专属本地硬件服务器枚举 JTAG，结束时关闭该服务器。

[开发目标与验证安排](docs/开发目标与验证安排.md) · [已记录的结果](results/)
