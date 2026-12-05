# Neon100G

Neon100G 开发面向 AUV1302 四路 40 GSa/s ADC 的 31.25 GBd 双偏振 QPSK 实时接收机。当前验收要求 XCVU13P 以 312.5 MHz 运行，开启软判决纠错和 CRC 后，在 FPGA 业务接口持续交付至少 104.000 Gb/s。

WP1 已放行 14 位固定标度 32 点 FDE，各 SLR 均衡组分配为 4、4、4、2。WP2 已切换到四位分层归一化最小和 QC-LDPC 加薄 BCH。真实速率 FIFO 接收九枚连续最坏六轮码字，XSim 从 589,824 个输入 LLR 到 18 个应用帧逐位核对，业务口实交 63,432 字节，按标称时钟折合 **0.099356 Gb/s**。单测并行薄 BCH、组帧、CRC 和同一应用端口时，完整超帧达到 **116.094096 Gb/s**，零反压、零载荷错位。全速 WP2 仍受内码计算和存储带宽限制。[当前开发报告](docs/WP2-Top4与QC切换.md) · [完整接收机 XSim](results/wp2-qc-burst-xsim.json) · [并行后段 XSim](results/wp2-qc-parallel-payload-xsim.json)

此前的 eBCH 实现中，稀疏 Top-4 Chase-64 单分量综合为 93,610 LUT，较窄的锥形整核按理想共享也需约 638,728 LUT，超过 260,000 LUT 止损线。较早的完整搜索接收机连续六枚四轮码字交付 42,288 字节，折算约 0.175 Gb/s。单测其两行并行组帧后段，完整超帧为 138.196 Gb/s。[TPC 止损裁决](results/wp2-top4-gate.json) · [WP1 放行与 eBCH 历史记录](docs/WP1放行与WP2实现.md)

在 1,024 组独立载荷与噪声的软件 AWGN 回归中，量化前硬判 BER 为 1.700057%。524,288 帧中有 6 帧拒收，5 个受损载荷帧的 193 个错位均被 CRC 检出，交付的 14,780,558,144 位零错。完整 FEC 顶层另用两种定向 LLR 输入复现了同一 CRC 碰撞，各交付 1 帧含 15 个错误位的载荷。低于 10⁻¹⁵ 的交付 BER 仍待取证。[独立 AWGN 数据](results/wp2-varied-awgn.json) · [所选顶层的漏检对照](results/wp2-paired-crc-collision-xsim.json)

新测的 Top-4 稀疏候选和两位非弱位幅度分别配合两档锥形搜索。1.65% 同一批 32,768 帧中，两档分别拒收 27 和 256 帧。64、32、16 候选分量及末轮纯硬判均已通过独立的逐位 XSim。[全速计算核裁决与瀑布数据](docs/WP2-Top4与QC切换.md)

## 工作点

| 项目 | 数值 |
|---|---|
| 四路输入 / 符号速率 | 4 × 40 GSa/s，31.25 GBd，32/25 原始采样/符号 |
| 正常 / 追赶服务量 | 100 / 112 双偏振符号/拍 |
| 毛速率 | 125.000 Gb/s |
| 业务帧格式 | 每 8,448 个双偏振符号含 3,524 字节应用载荷，理论净率 104.285038 Gb/s，WP2 硬件门限 104.000 Gb/s |
| 目标器件 | `xcvu13p-flga2577-2-i`，四个 SLR，总计 1,728,000 LUT、12,288 DSP48E2 |
| 验证工具 | Python 3.11 及 Vivado 2019.1 |

## 首轮结果

Vivado 2019.1 XSim 已对 4 组复系数、流式突发及有效间隔进行逐字核对。时域和频域两路各输出 399 个有效块、3,192 个双偏振符号，定点输出与各自参考逐位一致。频域结果对独立 16 抽头时域卷积的最大分量差为 1 个输出 LSB。ADC 采样调度遍历全部 25 个余数相位。

在新入样本当拍可读的条件下，读调度 RTL 停 64 / 120 拍后，分别用 534 / 1,000 拍清空积压。停 64 拍的最后一拍只取 104 个符号。XSim 用 256 个原始拍的 FIFO 水位模型检验了 1,000 轮停 64、运行 576 拍，丢拍和最终积压均为 0。停 64、运行 256 拍的过载对照丢 33,055 个原始拍。物理存储银行的端口带宽仍须独立验证。[均衡组 XSim](results/groups-xsim.json) · [调度 RTL XSim](results/fifo-grant-xsim.json) · [样本守恒计数](results/service-model.json)

软件积码候选把 17 个整数码字恰好装入 7 帧，每帧交付 3,524 字节，理论净率 104.285038 Gb/s。三档短 AWGN 用例实得前置硬判 BER 1.2828%、1.5262% 和 1.6273%，分别交付 7/7、5/7 和 3/7 帧。[整数帧预算](results/tpc-software.json) · [软码对照](results/tpc-awgn.json)

另一路回归从合成的均衡后 I/Q 开始，实际采集 XSim 四位 LLR 解映射器的输出，再交给软件积码译码。228,480 个软判值和独立参考逐位吻合。按 LLR 符号硬判有 3,374 位错，译码后七帧的 CRC、帧号和全部 197,344 个应用位均正确。[XSim 捕获与软件译码实绩](results/llr-xsim-tpc.json)

### 均衡组布局布线

Vivado 2019.1 在同一片 XCVU13P 的 SLR3 上独立布局布线，每个计算组每拍处理 8 个新双偏振符号，时钟约束为 3.200 ns。表中内部余量由重新打开已布线检查点测得。三次实现的全部可布线网络均已布通，路由错误为零。

| 实现 | LUT | DSP48E2 | 内部建立 / 保持余量（ns） | 含端口 WNS / WHS（ns） |
|---|---:|---:|---:|---:|
| 7 抽头，初版 | 14,273 | 1,344 | +0.059 / +0.039 | +0.059 / −0.080 |
| 7 抽头，共享乘积 | 34,557 | 672 | +0.581 / +0.030 | +0.581 / −0.080 |
| 32 点 FDE，共享乘积 | 58,370 | 648 | +0.654 / +0.019 | +0.654 / −0.080 |

32 点 FDE 将均衡跨度扩至 16 个 T/2 抽头，每组比 7 抽头时域少用 24 个 DSP、多用 23,813 个 LUT。按 112 路复制 14 组，单算频域均衡就约需 817,180 个 LUT 和 9,072 个 DSP，超过规划的均衡预算。各独立实现的端口均有物理位置警告，当前含端口保持余量为负。整板布线、FPGA 业务接口净吞吐及光学误码仍待实证。[时域初版](results/td7-inferred-ooc.json) · [时域共享版](results/td7-ooc.json) · [频域共享版](results/fde32-ooc.json)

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
