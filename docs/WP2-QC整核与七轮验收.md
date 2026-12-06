# WP2 全速 QC-LDPC 与薄 BCH 验收

2026-12-06。生产码型锁定为提升因子 256 的 QC-LDPC，加 56 个 BCH(1023,1003) 和 1 个缩短至 (824,804) 的分量。TPC 已归档。每个超帧的 255 个内码字对应 512 个业务帧，每帧交付 3,524 字节。每个内码字有 29 × 256 = 7,424 个校验，每轮实际参加 830 × 256 = 212,480 条边更新。[冻结校验矩阵](../results/wp2-qc-base.txt) · [历史裁决](WP2-Top4与QC切换.md)

**WP2 两项整链 XSim 均已通过，SLR3 物理门禁未过。** 36 银行、按剩余工作量派发的同一版 272 路接收机，在强制六轮及 1.65% AWGN 自适应七轮下各输入 255 枚码字，各交付全部 512 帧、1,804,288 字节，零反压、零错位。第 32 至 480 帧实交 **104.225 / 107.471 Gb/s**，按整个输入期均为 **104.284 Gb/s**。这版辅助单元的通道缓存占 1,086.5 个 BRAM36 等效，放置要求 994 个整块位置。29 银行提前预取方案的后验、校验消息和首轮缓存合计仍占 747 个 BRAM36 等效。SLR3 共有 672 个整块位置，WP2 配额为 560 个。WP3 至 WP5 等待同一实现满足业务吞吐与物理门限。[六轮整链 XSim](../results/wp2-qc-full-272-leading-forced-strict-period25-oldest-adaptive-balance-255-xsim.json) · [七轮整链 XSim](../results/wp2-qc-full-272-leading-strict-period25-oldest-adaptive-balance-255-xsim.json) · [整核放行记录](../results/wp2-qc-full-release.json)

## 放行口径

| 同版 36 银行原生 XSim | 强制六轮 | 自适应最多七轮 |
|---|---:|---:|
| 预设第 32 至 480 帧窗口 | 104.224564 Gb/s | 107.471205 Gb/s |
| 第 1 至 512 帧出口窗口 | 105.111137 Gb/s | 109.455628 Gb/s |
| 43,254 拍完整输入期对应的载荷速率 | 104.284459 Gb/s | 104.284459 Gb/s |
| 从复位后第一个计数拍到最终交付 | 95.576226 Gb/s | 100.611603 Gb/s |
| 交付字节 / 输入反压拍 / 错位 | 1,804,288 / 0 / 0 | 1,804,288 / 0 / 0 |
| 第六枚困难码字的实际轮数 | 6 | 7 |

所有出口窗口以 312.5 MHz 下实际业务握手为准。启动延迟影响冷启动速率，缓存排空影响有限输出窗口。两份原生轨迹的输入、业务参考、每码字轮数、逐帧及逐码字时刻均与各自的调度重放吻合。放行检查器另行比对两个 XSim 和对应物理尝试的 RTL/ROM 摘要。[逐项复算与源文件核对](../results/wp2-qc-full-release.json)

压缩 29 银行、16 个主上下文的完整超帧也已跑完。强制六轮与自适应七轮各交付 512 帧、1,804,288 字节，逐字节正确。输入分别反压 10,087 和 8,300 拍。按固定第 32 至 480 帧窗口为 **81.185 / 82.593 Gb/s**，第 1 至 512 帧为 86.232 / 87.623 Gb/s。指定难例仍在第七轮结束。[六轮原生 XSim](../results/wp2-qc-full-272-leading-link-sixbit-forced-255-xsim.json) · [七轮原生 XSim](../results/wp2-qc-full-272-leading-link-sixbit-255-xsim.json)

| 实验 | 达标条件 |
|---|---|
| XSim 强制六轮 | 关闭早停、连续输入、应用端口 ≥104.000 Gb/s、零输入反压、逐字节正确 |
| XSim 逐轮综合征早停 | 最大七轮，1.65% 真实 AWGN 窗口含种子 28,570,723 的第六枚码字，全部正确交付，应用端口 ≥104.000 Gb/s |
| 312.5 MHz SLR3 整核 OOC | LUT ≤265,000（目标 ≤245,000），DSP = 0，URAM ≤280，BRAM36 等效 ≤560，内部建立 ≥+0.100 ns，内部保持 ≥+0.020 ns，0 路由错误 |

## 后验精度与计数

每档使用原 64 组 AWGN 噪声。先核对量化前和量化后硬判错误总数，再对每个有序码字记录轮数。5 位试验在每次分层写回时做对称饱和，始终保留完整差分值参与当次校验。独立 Python 译码器按边排序，复核了指定难例和一个截位失效码字的全部 58,112 个外码硬判输入。[配对计数及逐码字轮数](../results/wp2-qc-adaptive.json) · [独立定点核验](../results/wp2-qc-quantization.json)

| 软件 AWGN | 后验写回 | 输入帧 | 拒收帧 | CRC 前载荷错位 | 已交付载荷错位 |
|---|---|---:|---:|---:|---:|
| 1.60% | 完整 | 32,768 | 0 | 0 | 0 |
| 1.60% | 饱和至 ±15 | 32,768 | 157 | 116,591 | 0 |
| 1.65% | 完整 | 32,768 | 0 | 0 | 0 |
| 1.65% | 饱和至 ±15 | 32,768 | 35 | 10,199 | 0 |

完整后验作为软判基准。进入最小值树的归一化幅度为 `min(7, (3*abs(q)+2)//4)`。单调性使每个排除本边的最小值可以在归一化之后取。原 RTL 的比较操作数已经是 3 位，`|q|=9` 起输出 7。对有符号 7 位输入的全部 16,384 对做了 10 和 15 两种截位核对。完整差分值仍参与当次后验写回。[校验计算 RTL](../rtl/qc_min_sum_lane.sv) · [枚举结果](../results/wp2-qc-quantization.json)

六位对称饱和至 ±31 的对照另外跑了 256 个完整超帧。使用第六轮 57 组外码综合征全零条件时，1.60%、1.65%、1.70% 的逐种子计数和全部 65,280 枚码字的停止轮数均与完整后验相同。36 银行和未压缩的 29 银行整链使用完整后验，压缩的 29 银行整链及 264 路批次单元使用 ±31。[六位后验软件原始结果](../results/wp2-qc-sixbit.json) · [完整后验对照](../results/wp2-qc-outer-stop.json)

## 轮数、缓存与业务速率

下表假设每个时钟都能用满所有校验路，按正确交付业务位计数。协议毛业务上限为 104.285038 Gb/s。计算上限使用 `路数 × 0.3125 × 成功交付位数 / (7,424 × 总轮数)`，单位 Gb/s。调度和访存开销会进一步降低实际速率。[逐种子工作量与服务上界](../results/wp2-qc-adaptive-gate.json)

| 软件 AWGN，内码综合征早停 | 平均轮数 | 跟上协议所需校验/拍 | 264 路业务上界 | 272 路业务上界 |
|---|---:|---:|---:|---:|
| 1.60% | 5.4075 | 236.676 | 104.285 | 104.285 |
| 1.65% | 5.8173 | 254.612 | 104.285 | 104.285 |
| 1.70% | 6.2823 | 274.960 | 100.079 | 103.112 |

1.65% 指定超帧开头的轮数为 5、6、6、6、6、7、7。理想服务模型按每 255 个码字占用 512 × 8,448 个线上符号，按种子数值顺序连续输入。1.65% 时 264/272 路等待服务的完整码字峰值分别为 2/1 枚。1.70% 的 32,640 枚码字共需 205,053 轮，分别积压到 1,302/354 枚。57,344 个编码区双偏振符号等于 3.5 枚码字，持续服务缺口会耗尽有限缓存。该模型另外假定正在服务的码字已移出前 FIFO。[队列模型与原始轮数](../tools/wp2_qc_adaptive_gate.py)

### 第六轮外码综合征复核

保留逐轮内码综合征判决。第六轮内码仍有综合征时，另外检查所有 57 个收到的薄 BCH 分量。仅在 57 个综合征全零时结束，否则继续使用第六轮原有的后验及校验消息跑第七轮。预判只读取接收硬判，输出仍需通过全套 BCH、序号和 CRC。硬件预判与读出共享硬判缓存，优先服务已就绪的业务输出。[判决 RTL](../rtl/qc_matrix_engine.sv) · [综合征流水](../rtl/qc_outer_probe.sv)

| 软件 AWGN | 第六轮后预判 | 总轮数 | 拒收/输入帧 | CRC 前载荷错位 | 272 路业务上界 |
|---|---|---:|---:|---:|---:|
| 1.60% | 57 组全零 | 87,921 | 0 / 32,768 | 0 | 104.285 Gb/s |
| 1.65% | 57 组全零 | 93,926 | 0 / 32,768 | 0 | 104.285 Gb/s |
| 1.70% | 57 组全零 | 200,776 | 32 / 65,536 | 154 | 104.234 Gb/s |
| 1.65% | 57 组均可作零至两位修复 | 92,862 | 3 / 32,768 | 21 | 104.275 Gb/s |
| 1.70% | 57 组均可作零至两位修复 | 192,985 | 133 / 65,536 | 714 | 104.073 Gb/s |

全零方案保留 1.65% 指定码字的第七轮。1.70% 的 104.234 Gb/s 为理想调度和已观测拒收率给出的业务上限，其中不含硬件复核的占用和队首等待。较宽的“可修复即停”条件在 1.65% 出现拒收。[512 次配对超帧实验](../results/wp2-qc-outer-stop.json)

原生 XSim 单测第六轮外码预判，输入同一指定超帧的 14,535 个接收硬判分量。255 枚内码字中，19 枚的第六轮外码综合征非零，指定第六枚包含在内。有 12 枚原本需要第七轮的码字因 57 个综合征全零提前结束。逐分量及按码字的硬件判决均与软件一致。[外码复核 XSim](../results/wp2-qc-outer-zero-probe-xsim.json)

## 完整接收链 XSim

272 路首版由 256 路主计算单元和 16 路辅助单元组成，两者分别处理完整码字。每 17 枚码字派发 16 枚给主单元、1 枚给辅助单元。业务口按接收次序退休。实际输入包括每帧的训练及导频空隙。发送端文件仅供检查，译码和调度都由接收信号驱动。记分器同时核对每个码字的 58,112 个外码输入位、真实 BCH 和 CRC 的判决，以及 512 位业务口上每个有效字节。[整链 RTL](../rtl/qc_full_receiver.sv) · [XSim 记分器](../sim/tb_qc_full.sv)

| XSim 工况 | 输入及交付 | 输入反压 | 业务端口实测 |
|---|---|---:|---:|
| 1.65%，内码早停，辅助单元接第六枚 | 9 枚码字，18 帧，63,432 字节，逐位一致 | 0 拍 | 第 2 至 18 帧 30.017 Gb/s，含冷启动 25.248 Gb/s |
| 同一窗口，第六轮另查 57 个外码综合征 | 9 枚码字，18 帧，63,432 字节，逐位一致 | 0 拍 | 第 2 至 18 帧 29.638 Gb/s，含冷启动 25.009 Gb/s |
| 同一窗口，辅助单元接第一枚，第六枚真实运行七轮 | 9 枚码字，18 帧，63,432 字节，逐位一致 | 0 拍 | 第 2 至 18 帧 154.561 Gb/s，含冷启动 33.943 Gb/s |

首版在第六枚码字等待较长，后续码字虽已算完，也要等待有序交付。已将辅助单元固定提前到每组首枚，在相同硬件快照上分别运行完整的六轮强制和七轮自适应工况。短窗口的分母是两个末字节握手之间的实测时钟拍数。完整超帧另外记录第 32 至 480 帧、第 1 至 512 帧和从复位起的计数。[首版 272 路端到端握手记录](../results/wp2-qc-full-272-adaptive-9-xsim.json) · [同一窗口加入外码复核](../results/wp2-qc-full-272-strict-9-xsim.json)

| 36 银行 272 路，单个完整超帧 XSim | 输入 LLR / BCH 分量 | 第 32 至 480 帧 | 第 1 至 512 帧 | 含启动全程 | 第六枚轮数 |
|---|---:|---:|---:|---:|---:|
| 强制六轮 | 16,711,680 / 14,535 | 101.527 Gb/s | 106.012 Gb/s | 95.439 Gb/s | 6 |
| 1.65% AWGN，最多七轮 | 16,711,680 / 14,535 | 99.873 Gb/s | 104.428 Gb/s | 96.005 Gb/s | 7 |

这两组均从协议节拍输入，每枚码字的 58,112 个外码输入位与全部业务字节都在 XSim 中逐项比较。将有序提交时间按 17 枚一组对齐，两次运行超过 200 拍的码字间隔都出现在辅助单元轮到输出时。最大间隔分别为 1,719 和 2,291 拍。[强制六轮整超帧](../results/wp2-qc-full-272-leading-forced-strict-255-xsim.json) · [自适应七轮整超帧](../results/wp2-qc-full-272-leading-strict-255-xsim.json)

另用接收端独立计算的逐字停止轮数和最终硬判重放调度，真实运行 FIFO、派发与退休控制、薄 BCH、CRC 和业务输出。对于原来的 17 字周期，两种工况的 255 个码字和 512 个业务帧的全部时间戳都复现了整链 XSim。将辅助单元改成优先服务最早可运行的码字，每 25 枚派发一枚，强制六轮和自适应工况的第 32 至 480 帧分别为 104.225、102.418 Gb/s。这项重放用于选择调度策略，正式放行仍取真实迭代计算端到端结果。[原调度六轮重放](../results/wp2-qc-dispatch-replay-forced-strict-period17-255-xsim.json) · [原调度七轮重放](../results/wp2-qc-dispatch-replay-strict-period17-255-xsim.json) · [25 字六轮](../results/wp2-qc-dispatch-replay-forced-strict-period25-oldest-255-xsim.json) · [25 字七轮](../results/wp2-qc-dispatch-replay-strict-period25-oldest-255-xsim.json)

七轮模式现可按两个引擎实际剩余的提升分组数派发。每枚码字准入时按六轮记账，每次发射扣除一组，早停释放剩余组，实际获准第七轮才增加一轮。一个 64 项的单比特队列记录码字的引擎归属，按原顺序交给 BCH。强制六轮继续按 25 字周期派发。相同配置的调度重放中，原定连续窗口为 104.225 / 107.471 Gb/s，首帧至末帧为 105.111 / 109.456 Gb/s，均无输入反压。正式结果取含真实内码迭代的整链运行。另一个未压缩的 29 银行整链在七轮模式下复现了首版的 99.873 Gb/s，并逐字节正确交付同一超帧。[六轮调度重放](../results/wp2-qc-dispatch-replay-forced-strict-period25-oldest-adaptive-balance-255-xsim.json) · [七轮调度重放](../results/wp2-qc-dispatch-replay-strict-period25-oldest-adaptive-balance-255-xsim.json) · [29 银行实际整链 XSim](../results/wp2-qc-full-272-leading-link-strict-255-xsim.json)

## 误码平层与 CRC

七轮内码综合征早停在 1.675% 的 8,192 帧中零拒收，1.70% 的 65,536 帧中拒收 32 帧，1.72% 的 8,192 帧中拒收 26 帧。后两档分别有 19、13 个 CRC 前受损业务帧，CRC 分别检出全部 154、78 个载荷错位所在的帧。由两个非零拒收点计算，拒收率的常用对数每增加一个百分点上升约 40.65。这个局部斜率反映瀑布段。对 10⁻¹⁵ 工作点须另外限制残余错位的联合分布。[软件瀑布与分量残余权重](../results/wp2-qc-adaptive-gate.json)

设第 i 个薄 BCH 分量的内码残余权重为 Wᵢ。只要每个 Wᵢ ≤ 2，整枚内码字最多 114 个分散错位可全部恢复。分布无关的界为 P(外码有错) ≤ P(存在 i 使 Wᵢ ≥ 3) ≤ Σᵢ E[组合数 C(Wᵢ,3)]。实测权重直方图给出样本统计，推广到工作点需要三位联合错误概率的上界。定向试验把每个分量的首尾各翻一位，114 位全部纠正。同一分量位置 0、1、2 同时翻转时译码器拒收。两种长度均已对 1,048,576 种综合征逐一做过 XSim 核对。[定向 BCH 对照](../results/wp2-qc-adaptive-gate.json) · [原生 XSim 综合征穷举](../results/wp2-qc-outer-exhaustive-xsim.json)

CRC-32 对错误记录的漏检概率等于其错误多项式落入 CRC 核的概率。在错误记录的 CRC 余数条件均匀时，该概率为 2⁻³²。软件定向测试构造了序号和 CRC 都相同的两条合法 QC+BCH 记录，编码后相距 1,192 位。译码输入为另一合法码字的高置信度 LLR，FEC 判决有效，业务数据含 15 个错位。该反例限制了把均匀余数模型用于任意陷阱事件的范围。[QC 码字及 CRC 碰撞对照](../tools/wp2_qc_floor.cpp)

1.50%、1.55% 分别使用 512 组独立载荷和噪声。六轮及七轮内码早停分别在相同输入下完成复测，每档均为 262,144 帧、7,390,363,648 个交付位零错。每档相当于 104 Gb/s 下约 0.0711 秒。即便采用独立位假设，每档单侧 95% 上界仍为 4.054 × 10⁻¹⁰。若仅把 512 个独立超帧视为独立试验，上界约 0.583% 每超帧。10⁻¹⁵ 保留为工作目标，数字板及光学 24 h 的证据另行记录。[六轮公开样本](../results/wp2-qc-working-points.json) · [七轮配对复测](../results/wp2-qc-working-points-7pass.json) · [置信界计算](../results/wp2-qc-adaptive-gate.json)

加入第六轮 57 个综合征全零的早停条件后，1.50% 和 1.55% 再次各交付 262,144 / 262,144 帧。CRC 前载荷错位、CRC 漏检和拒收均为零。三种判决方式复用同一批噪声，合计独立样本量仍为每档 7.390 Gbit。[七轮及外码全零预判的大样本复测](../results/wp2-qc-working-points-7pass-outer-zero.json)

## SLR3 硬存储

已独立布通的前缓存与输出后段合计占 20,868 LUT、16 URAM、36 BRAM36。按新配额，可留给其余逻辑 264 URAM 和 524 BRAM36。每块按 72 位读、72 位写估算，理想单方向端口宽度为 56,736 bit/拍。此前逐层直接写回架构在 104.000 Gb/s 六轮时需要 57,516.19 bit/拍。已测的固定移位硬 RAM 单元中，最省端口的一种每 32 路用 101.5 个等效硬块。按此单元线性拼接，264 路至少需 837.375 个，超过可用的 788 个。面积与带宽都需要在完整连接后重新测量。[原生映射与新配额复算](../results/wp2-qc-adaptive-gate.json) · [AMD BRAM 端口](https://docs.amd.com/r/en-US/ug573-ultrascale-memory-resources/Simple-Dual-Port-Block-RAM) · [AMD UltraRAM 端口](https://docs.amd.com/r/en-US/ug573-ultrascale-memory-resources/UltraRAM-Key-Features)

同一型号器件上对主单元全部后验银行做技术综合，每个银行均可独立读写，读口接可观察的校验输出。表中 LUT 包含这个观测逻辑。数字不包含输入、消息、辅助单元、综合征复核和后段。[36 银行原生综合](../results/wp2-qc-column36-posterior-synth.json) · [29 银行原生综合](../results/wp2-qc-link29-posterior-synth.json)

| Vivado 2019.1 后验存储综合 | 所测上下文数 | LUT | LUTRAM | URAM | BRAM36 等效 |
|---|---:|---:|---:|---:|---:|
| 36 个自然列银行，256 个校验/拍 | 32 | 12,248 | 0 | 264 | 590.5 |
| 29 个跨层转发银行，256 个校验/拍 | 16 | 9,527 | 0 | 264 | 401.5 |

新映射把每条边的写入位置与其下一次使用配成一个银行。对全部 830 条边连续走三轮，没有读写端口冲突。8 路真实 RTL 在两枚接收码字上强制各六轮，覆盖 89,088 个校验和 2,549,760 次边更新。对每个有效后验值、40 位校验消息及最终外码输入位逐项比对，差异为零。[银行映射生成与复核](../results/wp2-qc-link-banks.json) · [全图更新 XSim](../results/wp2-qc-link-update-xsim.json)

将每条边从产生层到消费层的存活区间逐一着色，830 个有效产生位置可复用为 345 个存储槽。跨迭代回绕、同一层内的尾部读和前部写均参加冲突检查。六位后验版在真实接收样本中触发 8,963 次饱和，复用地址后整轮的硬件结果继续与自然列地址参考逐项一致。[压缩寻址 XSim](../results/wp2-qc-link-update-sixbit-compact-xsim.json)

| 原生存储综合范围 | URAM | BRAM36 等效 | 加已布通前后段后的 BRAM36 |
|---|---:|---:|---:|
| 29 银行主核，完整后验和消息，16 个上下文 | 264 | 544 | 580 |
| 六位后验和消息，256+16 路，每个产生层独占槽 | 264 | 712 | 748 |
| 六位后验和消息，256+16 路，复用 345 个槽 | 264 | 631 | 667 |
| 同一压缩方法，256+8 路，辅助单元四个上下文 | 264 | 625 | 661 |
| 33 个码字同时更新、每字 8 路，共 264 路，单批后验和消息 | 264 | 521 | 557 |
| 同一批次，38 位无损校验状态，六位后验 | 264 | 514 | 550 |

33 字批次把不同码字打包在同一 RAM 数据口的不同位段。每拍读一次、写一次。40 位消息版本加上前后段合计 280 URAM、557 BRAM36，余 3 个 BRAM36 等效。38 位版本合计 280 URAM、550 BRAM36，余 10 个。批次装载、不同码字的早停调度、最终硬判输出及其额外缓存要在整链另行计费。[主核及消息](../results/wp2-qc-link29-posterior-messages-synth.json) · [独占槽 272 路](../results/wp2-qc-link29-posterior-sixbit-messages-plus16-synth.json) · [复用槽 272 路](../results/wp2-qc-link29-posterior-compact-sixbit-messages-plus16-synth.json) · [264 路单读口综合](../results/wp2-qc-batch33x8-post-messages-synth.json)

按冻结的提升位移为每层选择首个发射分组。264 路排程中，129,440 次有前驱的分组读均与其最近一次写入发射至少间隔 9 拍，29 层的 928 个发射拍之间零空拍，六轮共 5,568 拍。若批次可以无缝交替，内码计算上界为 104.8384 Gb/s。原生 XSim 用两枚码字验证了同一控制器和单读口银行的 5,568 次连续发射与连续退休，2,549,760 次边更新均与独立自然列模型相符。[地址调度逐读检查](../results/wp2-qc-batch-plan.json) · [单读口六轮 XSim](../results/wp2-qc-batch2x8-update-xsim.json)

264 路全批次 XSim 随后在 33 枚不同的接收码字上完成六轮。5,568 个连续更新拍加 8 拍流水首尾，共计 5,576 拍。42,071,040 次活跃边更新、压缩消息和最终 1,917,696 个外码输入位全部正确。初始化阶段在计时前向银行装入真实接收软值，业务端口持续速率由整链另测。[33 枚码字原生 XSim](../results/wp2-qc-batch33x8-update-xsim.json)

将同拍的提升位置改为 `组号 + 32 × 路号` 后，每个银行可在一个地址取齐 8 路。按此顺序重算，264 路继续保持零空拍，272 路每轮所需的空拍从 24 降至 16，后者的六轮计算上界变为 104.415 Gb/s。264 路控制器的两枚码字 XSim 复核通过。[跨步更新 XSim](../results/wp2-qc-batch2x8-strided-word-update-xsim.json) · [两种提升顺序的地址证明](../results/wp2-qc-batch-plan.json)

校验消息另有 38 位无损存储方式。相等的两个最小幅度可共用一个描述符，两个不同幅度有 28 种有序取值。29 度校验的 29 个外信息符号位异或为零，28 度校验只需保存 28 个符号位。XSim 遍历两种度数、所有最小值对和例外位置、28 个独立符号基向量及全零全一，共比较 1,755,000 条边消息。接入跨步单读口后，两枚接收码字的 2,549,760 次更新及最终硬判继续一致。[存储格式 XSim](../results/wp2-qc-batch-state38-xsim.json) · [分层更新 XSim](../results/wp2-qc-batch2x8-strided-state38-word-update-xsim.json)

按真实训练空隙、导频空隙和逐码字停止轮数重放 264 路的接收队列。若 33 枚码字在同一组 RAM 中同步换层，即便整枚码字瞬时装载，强制六轮的峰值仍为 106,016 个待装载符号，1.65% 的峰值为 164,544。将 33 枚分为 9、9、9、6 四组，错开地址相位并按六次访问分配准入名额，强制六轮可压至 52,640 个符号，低于前缓存的 57,344。相同分组在 1.65% 按空闲槽立即准入时，需要 112,256 个符号。分组计算尚未包含真实软字搬入占用的时钟。[准入模型、种子和峰值时刻](../results/wp2-qc-batch-admission.json)

272 路接口外壳的 Vivado 技术综合覆盖前 FIFO、双引擎派发、有序提交、薄 BCH、组帧、CRC 和业务口。用 32 个按块写入的银行把软字整理成双列后，外壳从 31,789 降至 27,332 LUT，硬存储为 16 URAM、36 BRAM36，DSP 为零。两个内码引擎在这项计量中作为黑盒。单测另外检查了 131,072 个输入块、4,096 对输出列，在 4,059 拍下游停读下无错序。[外壳综合](../results/wp2-qc-banked-input-shell-synth.json) · [输入分银行 XSim](../results/wp2-qc-pair-buffer-xsim.json)

辅助单元从 16 路缩为 8 路只节省 6 个 BRAM36，整套后验和消息加前后段仍超出配额 101 个 BRAM36。36 银行的初版整核在综合阶段停止，单独的主核后验混合映射已需 590.5 个 BRAM36。该版本没有布局布线结果。[8 路辅助单元原生综合](../results/wp2-qc-link29-posterior-compact-sixbit-messages-plus8-synth.json) · [36 银行整核综合日志凭据](../results/wp2-qc-full-272-ooc.json)

8 路全图动态转发单元的实际 SLR3 布线为 26,409 LUT、5 URAM、99 BRAM36、0 DSP、0 路由错误。内部建立 / 保持裕量为 −0.049 / +0.063 ns，建立关键路径由校验结果寄存器通向下一银行的 RAM 数据口。[8 路全图布线及关键路径](../results/wp2-qc-link-update-ooc.json)

折叠诊断链已用带握手的寄存器切开历史 `full_reg → padding_reg`。第一版布线后，最慢内部建立变为 +0.015 ns。后验输出再加弹性寄存器后，最慢内部路径从后验 BRAM 到新增寄存器，建立 / 保持为 −0.429 / +0.064 ns，两个版本均为 0 路由错误。该对照属于折叠链，272 路整核单独计量。[记录边界布线](../results/wp2-qc-burst-records-ooc.json) · [后验边界布线](../results/wp2-qc-burst-hard-cut-ooc.json)

六位校验单元另按变量度数固定边界。12 个可能连接五度变量的输入保留七位差分和对称饱和，其余 17 个输入的真实差分绝对值至多 21，更新后绝对值至多 28。优化后的单个校验综合为 886 LUT、0 DSP。8,192 组独立测试逐边比较更新后的后验和压缩消息。这个利用率只覆盖校验算术。[受限算术综合](../results/wp2-qc-1-check-sixbit-local-synth.json) · [逐边 XSim](../results/wp2-qc-1-check-sixbit-local-xsim.json)

264 路批次计算单元的原生实现覆盖 33 个独立的八路数据通路和真实后验、校验消息硬存储。Vivado 确认 0 个未解析黑盒，链接时为 826,470 LUT；`opt_design` 后为 824,589 LUT、467,186 FF、264 URAM、521 BRAM36、0 DSP、0 LUTRAM。SLR3 有 432,000 个 LUT 位置，放置检查单算必须使用完整 LUT6 的原语已需 433,038 个位置，报告 `Place 30-640` 并停止。上述两个 LUT 数分别对应全部逻辑用量和这一特定原语检查。吞吐前后段尚未计入这版内码的资源，建立、保持及路由结果均不可用。[实际链接、优化与放置报告](../results/wp2-qc-batch264-linked-ooc.json)

带转发的单码字八路计算通路独立综合为 23,619 LUT，跨步读版本为 19,857 LUT。八路局部写回版单独布线为 21,455 LUT、5 URAM、59 BRAM36、0 DSP、0 路由错误，内部建立/保持为 −0.153 / +0.065 ns。[八路数据通路](../results/wp2-qc-batch-word8-synth.json) · [跨步读数据通路](../results/wp2-qc-batch-word8-strided-synth.json) · [38 位消息硬存储](../results/wp2-qc-batch33x8-post-messages38-synth.json) · [局部写回布线](../results/wp2-qc-link-update-sixbit-compact-local-ooc.json)

将每个变量的所有访问固定在同一组银行，八组的宽度分别为 6、6、2、2、4、1、3、5。写入口最多只选 6 个来源，原先局部着色为 16 个。830 条边压缩为 336 个存储槽。真实接收码字的两组 XSim 分别验证了分组写回加入口寄存器，以及分组写回加跨步读和 38 位消息，两者均覆盖 2,549,760 次边更新，硬判无差异。八路跨步通路的综合用量降至 **13,532 LUT**，比相同提升顺序的原版少 6,325 LUT。33 份简单相乘为 446,556 LUT，尚未计入共用逻辑。[分组与端口复核](../results/wp2-qc-grouped-link-banks.json) · [入口流水 XSim](../results/wp2-qc-link-update-sixbit-compact-grouped-piped-xsim.json) · [批次 XSim](../results/wp2-qc-batch2x8-strided-state38-grouped-word-update-xsim.json) · [八路综合](../results/wp2-qc-batch-word8-strided-grouped-synth.json)

分组版在 SLR3 完成八路布线，得到 **15,188 LUT、5 URAM、58 BRAM36、0 DSP**，内部建立 / 保持为 **+0.136 / +0.063 ns**，26,752 条可路由网络全部布通。此前最多 16 个写入来源的局部版同样加入口寄存器后为 21,281 LUT、+0.047 / +0.064 ns。进一步将分组内转发由 587 次压至 483 次后，每个写入口最多选择 5 个来源，跨步八路通路的独立综合为 12,628 LUT。这一综合只计一个码字的八路算术和路由。[八路分组布线](../results/wp2-qc-link-update-sixbit-compact-grouped-piped-ooc.json) · [同流水级数的局部布线](../results/wp2-qc-link-update-sixbit-compact-local-piped-ooc.json) · [邻近分配](../results/wp2-qc-near-link-banks.json) · [八路综合](../results/wp2-qc-batch-word8-strided-near-synth.json)

压缩 29 银行整核原版的 16 路辅助单元在全连接后占 279,081 LUT。对同一检查点单独运行 `opt_design` 得 278,659 LUT、123,648 LUTRAM、970 个 BRAM36 等效。Vivado 放置时报告，单算 RAMB36E2 就需要 914 个位置，SLR3 只有 672 个。检查点 SHA-256 已与整核运行匹配。该版在确认物理失败后结束了余下主单元综合，整核没有 WNS 或 WHS。[辅助单元原生放置失败](../results/wp2-qc-partition-narrow-sixbit-ooc.json) · [对应整核实现记录](../results/wp2-qc-full-272-link-sixbit-hier-ooc.json)

辅助单元的新版输入将两个 256 软值列先写入暂存 RAM，再以每拍四组、每组 16 个软值按首次使用的层和银行分配。全部输入暂存和 29 个局部操作数银行综合为 **9,241 LUT、116 BRAM36、0 LUTRAM、0 DSP**。六个码字循环使用四个上下文，读取前一码字与分配后一码字重叠，393,216 个原始软值全部一致。接入真实辅助译码器后，种子 28,570,723 的第 1、第 6 枚码字分别运行五轮、七轮，116,224 个外码输入位与独立接收机相同。[端口分配](../results/wp2-qc-scatter-plan.json) · [输入存储综合](../results/wp2-qc-scatter16-synth.json) · [并行读写 XSim](../results/wp2-qc-scatter16-xsim.json) · [真实辅助译码 XSim](../results/wp2-qc-scatter16-helper-xsim.json)

固定层的另一种排程给 29 层各配八路，另设五组八路分担每层多出的四个提升分组。逐一核对一轮的 212,480 个标量依赖，最短前驱发射距离为 12 拍。将交互的层对直接各配硬 RAM 时，即使允许同层对所有边理想打包，仅基础后验及消息就需 852 个 72 位端口，超过外围扣除后的 788 个，还未计入辅助读写。按七层、七层、七层、七层、末层分配 64、64、64、64、16 路时，可以每 28 拍发起一轮码字访问，13 个码字槽循环，已核对标量访问依赖。这个排程的硬存储分配尚待验证。[时钟排程与端口计数](../results/wp2-qc-fixed-layer-plan.json)

辅助单元另将同一层最后一次更新的硬判按共同写地址打包。每组 16 个提升位置写一次，验证、外码综合征探测与有序输出共用一个按上下文及轮数标记的快照。新快照经过 16 次读出后生效。两枚真实码字在五轮和七轮分别停下，116,224 个外码输入位逐位正确。该次 XSim 覆盖辅助单元，整机业务口速率另行计量。[折叠硬判 RTL](../rtl/qc_hard_snapshot16.sv) · [真实接收软值 XSim](../results/wp2-qc-scatter16-helper-folded-xsim.json)

36 银行版采用按剩余工作量派发的 RTL 快照后，对同一版 16 路辅助银行关闭后验写回，保留真实软值装载、层地址和读出。Vivado 优化后，该切片已需 **49,948 LUT、994 个 RAMB36E2 加 185 个 RAMB18，合计 1,086.5 个 BRAM36 等效**。SLR3 只有 672 个 RAMB36 位置，放置器报出 `Place 30-640`。此次实现止于辅助银行放置，整核时序没有生成。[同快照布局日志与资源报告凭据](../results/wp2-qc-full-272-strict-period25-oldest-adaptive-balance-hier-ooc.json)

将辅助单元的逐轮校验折叠到 16 个提升位置一组后，每个快照读取 31 组，在后 16 组的每拍算出 29 × 16 个综合征。独立自然下标模型覆盖合法码字、随机位图和跨越提升边界的稀疏错位。原生 XSim 逐项核对 35 个码字的 259,840 个综合征位，差异为零。[综合征扫描 RTL](../rtl/qc_scan_syndrome16.sv) · [逐位对照](../results/wp2-qc-scan-syndrome16-xsim.json)

在六码字辅助译码测试中，四个上下文循环复用。接收序号按 0、5、6、1、2、3 取自相同 AWGN 向量，停止轮数为 5、7、6、6、6、6。每个码字交付期间对两个 BCH 分量各停读 11 拍，393,216 个输入软值最终产生 348,672 个正确的外码输入位。流式综合征单元独立技术综合为 **10,779 LUT、18,745 FF、0 DSP**。[上下文复用与停读](../results/wp2-qc-scatter16-helper-folded-6words-xsim.json) · [综合征单元资源](../results/wp2-qc-scan-syndrome16-synth.json)

冻结矩阵的 256 列中，有 210 列的操作数位置在所有相邻层中相同，其余 46 列只跨一个相邻位置。按这些固定边界分为九组银行后，实际需要跨银行的转发由上版的 483 处降至 332 处，每个写口最多选三个来源。三轮地址遍历核对 637,440 次写入和 571,904 次转发读，端口冲突为零。定点饱和掩码随每个银行中的最大列度数生成。[冻结图分组](../results/wp2-qc-ordered-groups.json) · [地址与端口核对](../results/wp2-qc-ordered-link-banks.json)

九组银行的八路实际计算通路综合为 **11,865 LUT**，比上一版的 12,628 少 763。两枚真实码字的六轮 XSim 复核了 2,549,760 次边更新，外码输入与独立译码器逐位相符。按 33 份计算通路相乘为 391,545 LUT，共用硬存储控制、接收 FIFO 与业务后段尚需额外资源。[八路综合](../results/wp2-qc-batch-word8-strided-ordered-synth.json) · [原生 XSim](../results/wp2-qc-batch2x8-strided-state38-ordered-word-update-xsim.json)

33 份九组银行通路和共享状态 RAM 完成无黑盒链接，原生报告为 445,386 LUT。Vivado 优化后得到 **440,863 LUT、443,664 FF、264 URAM、514 BRAM36、0 DSP**。较上一份原生 264 路网表的 824,589 LUT 减少 383,726。当前计算部分仍比整个 WP2 的 265,000 LUT 上限多 175,863，也已超过 SLR3 的 432,000 LUT。该次运行按资源门限在放置前结束，未生成整核时序与位流。[264 路原生网表和资源门限](../results/wp2-qc-batch264-strided-state38-ordered-gated-linked-ooc.json)

流式综合征接入辅助译码器后的六码字 XSim 同样在 5、7、6、6、6、6 轮结束，348,672 个外码输入位全部一致。256 路主单元的硬判快照改用每列最后一个操作数所在的银行，每个银行每拍取一列，最多 16 拍取齐。另以 21 个独立位图验证同时写入与读出、16 个上下文回绕，以及上下文和轮数标签相同的重新写入，共比对 1,376,256 个自然下标硬判位。[接入真实辅助译码器](../results/wp2-qc-scatter16-helper-scanned-6words-xsim.json) · [主单元硬判缓存](../results/wp2-qc-main256-hard-xsim.json)

主单元硬判缓存独立综合用 384 LUT、65,561 FF、116 BRAM36 和 0 DSP。16 路辅助译码器接入分散写入和折叠硬判、仍并行计算全部综合征的版本用 126,519 LUT、89,257 FF、308 BRAM36 和 1 DSP，LUTRAM 为零。原生分层报告将此 DSP 定位到顶层剩余工作量计数；该计数的各项现已改成常量选择。[主硬判综合](../results/wp2-qc-main256-hard-synth.json) · [16 路辅助译码器综合](../results/wp2-qc-scatter16-helper-folded-synth.json)

分散写入和逐组综合征接入主辅整链后，9 枚真实码字的 XSim 从 589,824 个 LLR 到 18 帧、63,432 字节，输入反压和逐字节差异均为零。种子 28,570,723 的第六枚运行七轮。第 2 至 18 帧的 154.561 Gb/s 是有限突发。该配置的调度重放与真实整链的全部 9 项码字时间戳、18 项业务时间戳及计数器完全相同。[短窗真实整链](../results/wp2-qc-full-272-leading-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-9-xsim.json) · [逐项复核](../results/wp2-qc-full-release.json)

主单元另设 1,024 组提交 FIFO，将已完成的码字释放给下一个输入，输出仍按码字原序提交 BCH。主单元只有一组折叠硬判快照时，自适应完整超帧的**调度重放**为 69.045 Gb/s，出现 18,015 拍输入反压。将等待 57 个分量传完的码字锁存在独立寄存器，扫描器可同时校验其他码字。相同噪声和调度下的重放变为 110.390 Gb/s、零反压，强制六轮为 104.225 Gb/s、零反压。两次从首次入样开始计时分别为 100.377 和 93.473 Gb/s。完整真实译码和同源 SLR3 OOC 分别列入放行记录。[共享快照重放](../results/wp2-qc-dispatch-replay-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-mainfold-queue-255-xsim.json) · [独立输出锁存七轮重放](../results/wp2-qc-dispatch-replay-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-255-xsim.json) · [六轮重放](../results/wp2-qc-dispatch-replay-link-sixbit-forced-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-255-xsim.json)

### 分层状态存储端口

将 29 层固定分给 64、64、64、64、16 路计算组，每 28 拍引入一次码字轮次，13 个上下文循环。每轮需保存 212,480 个 6 位后验和 7,424 个 38 位校验状态，共 1,556,992 位。冻结图给出每份数据的产生和使用时刻，允许写端延后或读端提前至多一拍后，可用 264 个 72 位 URAM 端口和 1,041 个 36 位 RAMB18 端口排下所有读写，每个银行有 448 个地址。相位边界最多 60,848 位需暂存于端口寄存器。[地址排程与配额](../results/wp2-qc-segmented-ports.json)

物理端口 RTL 在 36 个访问周期、1,008 拍中运行。每个银行每拍注入独立数据，记分器按原生产生时刻核对两次地址回绕。1,305 个端口共比对 **48,175,236 位，零差异**。后验与校验消息的算术、计算组到银行的数据选择、输入装载和输出交付另需计入整核。[全部端口原生 XSim](../results/wp2-qc-segmented-ports-xsim.json) · [分银行 RTL](../rtl/qc_phase_fabric.sv)

逐位恢复真实生产和消费引脚后，原始分配有 34,432 个存储写入位和 45,290 个计算读入位各需在 28 个来源中选择。实取 3 个 URAM 和 3 个 RAMB18 的写口，加五个计算组各一整条校验通路的读口，综合用 **10,346 LUT、12,282 FF**。测量包括 324 个单比特写选择器和 1,060 个单比特读选择器。对应 XSim 比对 116,256 位，全部正确。[全图连接计数](../results/wp2-qc-phase-endpoints.json) · [选择器综合](../results/wp2-qc-phase-endpoints-synth.json) · [选择器 XSim](../results/wp2-qc-phase-endpoints-xsim.json)

每条校验通路恰在写回后第 356 个有效拍读取自己的状态。直接将 272 × 38 股线连到一组共地址的 144 个 URAM，可以消去这 10,336 个写选择器及对应的读选择器。原生 XSim 采用全部 144 个厂商 URAM 原语，在两次复位、地址多次回绕和 84 拍停顿中核对 16,000,128 位，零差异。另为剩下的后验赋予 120 URAM、1,048 RAMB18 的时刻与地址。计算得到的总状态存储加已测外围刚好占用 280 URAM 和 560 BRAM36，输入装载及输出硬判还需集成并计费。[直接连线与端口分配](../results/wp2-qc-fixed-state-plan.json) · [URAM 原语 XSim](../results/wp2-qc-fixed-state-xsim.json)

该固定状态存储单元在 SLR3 独立布线为 **15 LUT、18 FF、144 URAM、0 DSP，内部建立 / 保持 +0.264 / +0.116 ns**。41 条可布线网络全部布通。数据位直接连 OOC 端口，20,675 个端口网隐式连接，内部最慢路径来自地址寄存器到 URAM 地址脚。[SLR3 原生布线](../results/wp2-qc-fixed-state-ooc.json)

在已直接接回所有校验消息的前提下，进一步复用 6 位后验的源线和目的线，冻结图全部 212,480 个后验值每轮仍各传一次。四次分配后，按标量后验计数的源线与目的线组合从 423,177 降至 373,017。相同六个后验银行和五条校验通路的原生综合均为 **9,029 LUT**，FF 从 10,380 增至 11,424。该分配未取得 LUT 收益。采用专用进位链的独立六位校验通路则从 886 降到 866 LUT，归一化另用显式查表时为 881 LUT，两种映射各与独立软件逐边核对 8,192 个校验。[原分配综合](../results/wp2-qc-phase-endpoints-local-0-synth.json) · [局部分配综合](../results/wp2-qc-phase-endpoints-local-4-synth.json) · [逐位 XSim](../results/wp2-qc-phase-endpoints-local-4-xsim.json) · [进位链综合](../results/wp2-qc-1-check-sixbit-local-carry-synth.json) · [幅度查表综合](../results/wp2-qc-1-check-sixbit-local-magnitude-synth.json)

272 路压缩实现中，主计算单元的 29 个首轮输入银行在同一冻结快照下完成独立优化。实际用量为 **136,949 LUT、812 个 RAMB36E2 和 58 个 RAMB18E2**，合计 841 个 BRAM36 等效。SLR3 只有 672 个 RAMB36 位置，Vivado 报出 `Place 30-640`。该结果只包含主单元接收软值的暂存、选列和旋转，已超过整核 560 个 BRAM36 的配额 281 个。放置停在这一分区，整核 WNS、WHS 和位流均待取得。[同一快照的原生资源和放置日志](../results/wp2-qc-full-272-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-hier-ooc.json)

含线性扫描综合征的完整 16 路辅助译码单元完成原生综合，实占 **91,587 LUT、97,801 FF、308 BRAM36、0 LUTRAM、0 DSP**。保留整字并行校验的折叠版本用了 126,519 LUT 和 1 个 DSP。六枚真实码字上的迭代轮数和全部 348,672 个外码输入位已逐位复核。这项综合覆盖辅助单元，主单元及应用接口另行计费。[扫描版辅助单元综合](../results/wp2-qc-scatter16-helper-scanned-synth.json) · [六码字 XSim](../results/wp2-qc-scatter16-helper-scanned-6words-xsim.json)

在 144 个 URAM 的两端各增加 10,336 个本地数据寄存器后，原生 XSim 的 16,000,128 位比较仍然一致。SLR3 实际布线为 **15 LUT、20,690 FF、144 URAM、0 DSP**。20,714 条可路由网络全部布通。内部建立 / 保持为 **+0.288 / +0.068 ns**，保持关键路径经过实际的寄存器到 URAM 数据脚。含外部端口的 WHS 为 −0.080 ns。[带边界寄存器的 SLR3 布线](../results/wp2-qc-fixed-state-registered-ooc.json) · [带停顿的 XSim](../results/wp2-qc-fixed-state-registered-xsim.json)

主单元的首轮软值改用 8 个各含 32 列的物理银行，16 个码字槽共用两套入口旋转器。每个操作数寄存器只接一个银行。29 层共用 60 个 RAM 读拍，各层需要 1 至 5 拍。输入连续送入两整枚码字时，每个银行最多暂存一个延迟写入的列。原生综合为 **23,200 LUT、40,244 FF、116 BRAM36、0 LUTRAM、0 DSP**。XSim 同时进行写入、读出与延迟消费，跨 16 个上下文核对 20 枚码字、1,310,720 个软值，逐位正确。[逐列分配与冲突检查](../results/wp2-qc-channel-prefetch.json) · [原生技术综合](../results/wp2-qc-channel-prefetch-synth.json) · [XSim](../results/wp2-qc-channel-prefetch-xsim.json)

第一版预取调度的 255 码字重放中，强制六轮和自适应七轮的第 32 至 480 帧速率分别为 **87.058 / 101.327 Gb/s**，输入反压 8,070 / 142 拍。重放使用接收侧已有判决，验证对象是调度与业务握手。首轮读口的资源节省已得到综合证实，整链吞吐另以真实内码核取证。[六轮调度重放](../results/wp2-qc-dispatch-replay-link-sixbit-forced-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-prefetch-255-xsim.json) · [七轮调度重放](../results/wp2-qc-dispatch-replay-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-prefetch-255-xsim.json)

算术单元把两个最小值的选择、符号与加法器进位输入合入同一个 LUT。六位后验减去旧消息的真实范围是 [−38,38]，折回至六位补码的两端仍落在同一个饱和幅度档，因此归一化的每一输出位可以单用一个 LUT6。单路原生综合为 **726 LUT、1,397 FF、0 DSP**。与普通六位单元的 886 LUT 相比节省 160。8,192 组原生 XSim 按排除本边后重新计算最小值的独立模型验证了 233,472 条活跃边。[校验算术综合](../results/wp2-qc-1-check-sixbit-local-selected-synth.json) · [逐边 XSim](../results/wp2-qc-1-check-sixbit-local-selected-xsim.json)

八银行预取缓存独立放入 SLR3 后实占 **23,212 LUT、40,294 FF、116 BRAM36、0 DSP**，33,710 条网络全部布通。内部建立 / 保持为 **+0.114 / +0.074 ns**。计入端口假定延时后的全路径 WNS / WHS 为 −0.004 / −0.080 ns。最终选用的调度在末个 RAM 读返回拍同时申请下一层，避免读写握手空拍。固定业务窗口的重放结果为六轮 **104.225 Gb/s**、自适应 **109.904 Gb/s**，均零输入反压。高于线速的输出窗口包含积压排空。连续无反压的整个输入期为 43,254 拍，对应 104.284 Gb/s 的帧载荷。第一版串行预取的整核 OOC 在保存三个分区检查点后由提前预取版接替。[物理缓存布线](../results/wp2-qc-channel-prefetch-ooc.json) · [六轮重放](../results/wp2-qc-dispatch-replay-link-sixbit-forced-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-prefetch-ahead-255-xsim.json) · [七轮重放](../results/wp2-qc-dispatch-replay-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-prefetch-ahead-255-xsim.json)

将 272 个校验计算单元和上述 144 个 URAM 连成真实校验消息反馈环。在种子 28,570,723 的第一、第六枚码字上分别运行五轮和七轮，核对 89,088 个校验、2,549,760 次边更新和 116,224 个外码输入位，全部一致。此试验由独立标量译码器逐校验提供后验操作数。每八路连同本地寄存器、压缩和还原逻辑，原生综合为 **6,182 LUT、14,190 FF、0 DSP**。[算术与状态反馈 XSim](../results/wp2-qc-fixed-compute-xsim.json) · [八路计算组综合](../results/wp2-qc-fixed-compute-cluster.json)

另外验证了后验原址复用。冻结校验图中，两条来自不同层的 18 位流共用一个 RAMB18E2 的两个端口，各占互不相交的地址区。每拍先读旧值再写新值。原生 XSim 连续 4,096 拍完成 8,192 次写入，比对 129,024 个到期读取的数据位，零差异。完整端口分配、地址发生器面积和 267 路计算组的物理资源另需核验。[完整调度及局部地址证明](../results/wp2-qc-recycling-ports.json) · [厂商 RAM 原语 XSim](../results/wp2-qc-recycling-ports-xsim.json)

29 银行提前预取版采用了与完整接收机相同的 16 个主计算上下文、4 个辅助上下文、六位后验、40 位校验消息和压缩地址。将全部 89 个真实后验及消息阵列与同一版本的首轮缓存检查点链接，确认零黑盒并运行 `opt_design`。结果为 **36,360 LUT、264 URAM、701 RAMB36E2、92 RAMB18E2、0 DSP**。仅这部分已经用到 747 个 BRAM36 等效，比整核配额多 187 个。实际放置因 SLR3 只有 672 个整块位置报 `Place 30-640`。算术、附加输入及硬判缓存、BCH 和 CRC 均在该计数之外。[同版存储放置、检查点摘要与原生报错](../results/wp2-qc-ahead-memory-occupancy-ooc.json)

### 267 路后验存储与真实码字的逐拍复核

固定 89 个提升计算位置，每个位置并行处理三枚码字。29 层每层每拍有三个固定位置，另两个位置分担每层多出的四个提升校验。每 84 拍接受一组三枚码字的一次迭代，14 组复用。按线上载荷计算，连续六轮的理想计算上限为 105.292 Gb/s。每组需要传输 637,440 个独立六位后验。

冻结图的 2,490 条常设 18 位流和 3,320 次额外位置传输已逐一排到物理端口。123 个 URAM 承载 460 条时间对齐的流，其余后验用 11 个 RAMB36E2 和 1,024 个 RAMB18E2。每个 BRAM 同时服务的两条流使用互不相交的地址区。每轮校验状态按 141 个 URAM 计入。加上已测前后段后，硬存储小计为 **280 URAM、559 BRAM36 等效**。URAM 两端所需固定延迟为 110,844 个数据寄存器。首次软值装载、最终硬判和判断早停所需的附加电路仍需纳入整核。[逐拍物理分配](../results/wp2-qc-recycling-fabric.json)

用种子 28,570,723 的第一、第六、第二枚码字，按实际地址读写共享存储。空槽每拍覆盖旧数据。标量参考按自然变量地址、逐边排除本边计算最小值。软件逐拍模型运行 8,274 拍，核对 **4,462,080 次边更新、133,632 次非首轮校验状态读回和 174,336 个外码输入位**，全部一致。三枚码字各自的内外综合征给出 **5 / 7 / 6 轮**，与独立接收机一致。模型对三枚均计算满七轮，以便比较后续迭代。[逐拍码字结果与输入摘要](../results/wp2-qc-recycling-awgn.json)

原生 RTL 样本包含浅 BRAM、深 BRAM 和 72 位 URAM 各一块。八条实际分配流的地址均由片内相位和轮次计数器产生。XSim 在 10,752 拍、558 拍暂停、两次复位中核对 1,210,716 位，零差异。该测试覆盖真实存储和地址逻辑，业务交付仍以完整接收机为准。[内部寻址 XSim](../results/wp2-qc-recycling-control-xsim.json)

同一组存储及地址发生器已在 SLR3 布通，实占 **914 LUT、1,048 FF、1 URAM、1.5 BRAM36 等效、0 DSP**，1,577 条网络全部布通。内部建立 / 保持为 **+0.413 / +0.067 ns**。完整校验状态与整个后验阵列另行计费。[内部寻址 SLR3 布线](../results/wp2-qc-recycling-control-ooc.json)

| 同一寻址样本，SLR3 原生布局布线 | LUT | FF | URAM | BRAM36 等效 | 内部建立 / 保持 |
|---|---:|---:|---:|---:|---|
| 原逐位选择 | 914 | 1,048 | 1 | 1.5 | +0.413 / +0.067 ns |
| 按字推断地址 ROM | 260 | 917 | 1 | 7 | +0.524 / +0.066 ns |
| 显式 LUT 地址表 | 392 | 981 | 1 | 1.5 | +0.642 / +0.065 ns |
| 按相位保存地址游标 | 454 | 917 | 1 | 1.5 | +0.573 / +0.068 ns |
| 规则循环按相位增量递推 | 343 | 943 | 1 | 1.5 | +0.526 / +0.065 ns |

按字推断多用了 5.5 个 BRAM36，超过存储小计余下的 1 个。独立码字版本采用显式 LUT 地址表。同一地址样本比原实现少 522 LUT，1,200 条网络全部布通，零路由错误。其 1,210,716 位 XSim 检查全部正确。该 OOC 的全路径保持为 −0.080 ns，表中保持值针对内部同步路径。[按字推断布线](../results/wp2-qc-recycling-control-array-ooc.json) · [显式 LUT 寻址 XSim](../results/wp2-qc-recycling-control-logic-xsim.json) · [显式 LUT 寻址布线](../results/wp2-qc-recycling-control-logic-ooc.json)

按相位保存游标的版本在同样的暂停与复位序列中逐位通过，较显式 LUT 地址表增加了 62 个 LUT，减少 64 个 FF。后验数据仍存入原生 RAM。[游标 XSim](../results/wp2-qc-recycling-control-cursor-xsim.json) · [游标布局布线](../results/wp2-qc-recycling-control-cursor-ooc.json)

配对布局剩余的 1,024 个独立地址口中，984 个可由固定相位增量递推，40 个辅助端口保留原地址表。相同物理样本的递推版比显式列表少 49 LUT、38 FF。原生 XSim 覆盖 558 次暂停和两次复位，逐位核对 1,210,716 位。完整阵列的节省量须以联合综合计量。[递推寻址 XSim](../results/wp2-qc-recycling-control-step-xsim.json) · [递推寻址 SLR3 布线](../results/wp2-qc-recycling-control-step-ooc.json)

同一版的第一个 48 银行后验分区经 Vivado 综合，含实际算术输出到写口的选择和寻址，共 **6,549 LUT、5,300 FF、28 BRAM36 等效、0 URAM、0 DSP、0 LUTRAM**。递推版另已将十二个短后验银行换成 RAMB36E2，以便接入 28 URAM 的深入口。[分区网表与原生资源凭据](../results/wp2-qc-recycling-inner-local-paired-partitioned-synth-cyclic_memory_0.json)

267 路按三枚码字并排计算时，各码字须能独立启动与复用。在指定 1.65% 超帧中，255 枚码字实际平均需要 5.772549 轮。按输入顺序每三枚同时退出，则每组要等最慢的码字，平均 6.188235 轮。即使每 84 拍无空档地执行三枚各一轮，业务速率上限也只有 **102.089 Gb/s**。RTL 已为三枚码字各自设置有效位与首轮位，测试向量在第 0、2、1 次访问分别投入三枚码字。[整链逐码字轮数摘要](../results/wp2-qc-full-272-leading-strict-period25-oldest-adaptive-balance-255-xsim.json) · [独立码字的 RTL 记分器](../sim/tb_qc_recycling_inner.sv)

### 物理存储、逐码字早停与入口容量

29 银行提前预取的首轮缓存已在 SLR3 布通，实占 **24,197 LUT、40,315 FF、116 BRAM36、0 DSP**。33,682 条网络全部布通，内部建立 / 保持为 **+0.103 / +0.080 ns**。该版的 747 BRAM36 存储放置反例已核对首轮缓存检查点摘要，外层综合在保留四个检查点后停止。另一个 1,305 银行的状态阵列已完成 21 个原生检查点的链接与优化，零黑盒，共 8,613 LUT、264 URAM、520.5 BRAM36、0 DSP。该计数覆盖存储和内部寻址，未计入计算到存储的选路逻辑。[提前预取缓存布线](../results/wp2-qc-channel-prefetch-ahead-ooc.json) · [容量反例对应的整核尝试](../results/wp2-qc-full-272-link-sixbit-period25-oldest-adaptive-balance-scatter-scan-mainhold-queue-prefetch-ahead-hier-ooc.json) · [1,305 银行联合综合](../results/wp2-qc-segmented-ports-partitioned-synth.json)

267 路的新层时刻表保留原校验矩阵和分层更新顺序。第 28 层最后一个算术写回在第 1,163 拍，下一次访问在第 1,176 拍，间隔 **13 拍**。1,044 条后验流经固定寄存器对齐后，两两共用 522 个 512 × 36 的 RAMB18，另有 1,024 个独立地址口。含已知前后段的硬存储小计为 **280 URAM、557 BRAM36**。软件按物理地址重放种子 28,570,723 的三枚码字，4,462,080 次边更新与 174,336 个外码输入位全部一致。[完整分配与时刻](../results/wp2-qc-recycling-paired-fabric.json) · [逐拍接收模型](../results/wp2-qc-recycling-paired-awgn.json)

42 个物理码字槽已经实现独立启动、续算、退休和过期判决检查。下表使用真实接收机产生的逐轮停止记录驱动 RTL 控制器，逐拍重放原协议输入。计数包括尚未凑满一枚码字的软值，每 4 个软值折合一个双偏振符号。第六轮收到 57 组外码综合征全零时可提前退出。指定难码字在自适应控制器上仍运行七轮。

| 控制器原生 XSim | 码字数 | 实发码字迭代 | 等待启动的软值峰值，折合双偏振符号 |
|---|---:|---:|---:|
| 强制六轮，指定超帧 | 255 | 1,530 | 39,744 |
| 自适应七轮，指定超帧 | 255 | 1,472 | 60,208 |
| 强制六轮，连续 64 个超帧 | 16,320 | 97,920 | 40,736 |
| 自适应七轮，连续 64 个超帧 | 16,320 | 93,926 | 113,592 |

以上四组全部正确退休，未发生迟到判决。原 57,344 符号缓存比指定自适应窗口的峰值少 2,864 个符号。控制器试验对接的是判决重放，完整吞吐仍依赖软值装载、综合征计算和业务出口。[六轮指定窗口](../results/wp2-qc-recycling-admission-forced-xsim.json) · [七轮指定窗口](../results/wp2-qc-recycling-admission-adaptive-xsim.json) · [六轮长序列](../results/wp2-qc-recycling-admission-forced-long-xsim.json) · [七轮长序列](../results/wp2-qc-recycling-admission-adaptive-long-xsim.json)

入口已按 28 个 URAM 银行、每银行 2,048 行实现，阵列可存 **229,376 个双偏振符号**。相应将 12 个延迟小于 512 拍的 72 位后验存储从 URAM 换到 BRAM36，与原 16 URAM 加 12 BRAM36 的入口互换资源。XSim 逐符号核对 1,538,168 个符号，64/120 拍停读与四次重复停顿后均按序交付，过载反例在满时拒收 1,747 拍。含读流水寄存器在内的峰值为 229,596 个符号。12 个替换后验银行用原生 RAMB36E2 另行逐位核对 3,226,752 位，零差异。首轮软值分发与最终硬判输出仍需计费。[入口和后验替换原生 XSim](../results/wp2-qc-recycling-front-xsim.json)

28 个银行的前缓存连同 12 个替换后验银行已在 SLR3 完成布局布线，用 **12,043 LUT、2,130 FF、28 URAM、12 BRAM36、0 DSP**。12,684 条网络全部布通，内部建立 / 保持为 **+0.192 / +0.066 ns**，DRC 违规数为零。OOC 接口采用零延时约束，含接口的全路径保持最差为 −0.078 ns。以上为该单元的布局布线数据。[原生布线与时序](../results/wp2-qc-recycling-front-ooc.json)

## 首轮接收软值的物理读口

种子 28,570,723 的完整超帧含 255 枚内码字。28 个物理读口各用独立行地址，输入照常顺序写入，最老码字最后一次读取后才归还空间。每种模式均在 XSim 中将 1,044,480 个读回的 64 位块逐个与接收端量化 LLR 核对，共 16,711,680 个软值。四次运行的输入反压、物理同址冲突和样值差异均为零。

| 首轮排列 | 迭代调度 | XSim 读回块数 | 调度中待消费数据峰值 | 最早需要时尚未就绪的块 |
| --- | --- | ---: | ---: | ---: |
| 原顺序 | 强制六轮 | 1,044,480 | 433,344 bit | 0 |
| 原顺序 | 自适应七轮 | 1,044,480 | 507,968 bit | 0 |
| 列内固定连线重排 | 强制六轮 | 1,044,480 | 328,384 bit | 0 |
| 列内固定连线重排 | 自适应七轮 | 1,044,480 | 392,512 bit | 0 |

按每列 256 个接收软值做 `z → 237z mod 256` 重排，含跨输入拍拼列和输出余量共四级流水。自适应窗口的首轮暂存峰值比原顺序少 **115,456 bit**。表中块数来自真实入口 RTL，暂存峰值来自因果读调度的软件逐拍统计。本次读地址由调度文件驱动，267 路运算输入引脚、片上仲裁器与业务出口另行验收。[原顺序六轮 XSim](../results/wp2-qc-recycling-channel-forced-xsim.json) · [原顺序七轮 XSim](../results/wp2-qc-recycling-channel-adaptive-xsim.json) · [重排六轮 XSim](../results/wp2-qc-recycling-channel-column-forced-xsim.json) · [重排七轮 XSim](../results/wp2-qc-recycling-channel-column-adaptive-xsim.json)

随后把实际读地址的生成接回 RTL。28 个银行按相邻四个共用行地址，七个仲裁器各自保留活跃码字的读指针。每个仲裁器的 20,480 bit 只读表由固定校验矩阵的首次消费时刻生成。XSim 仅将实际码字启动数送到仲裁器，按每拍的读口有效位、地址、码字标签、列内位置与返回的接收软值逐项检查。六轮、七轮各读回 **16,711,680 个软值**，两次均正确归还 255 枚码字的空间，输入反压、同址冲突与比较差异均为零。[强制六轮原生 XSim](../results/wp2-qc-recycling-reader-forced-xsim.json) · [自适应七轮原生 XSim](../results/wp2-qc-recycling-reader-adaptive-xsim.json)

共用行地址和提前预取会增加在读口之后等待消费的数据。上述硬件请求序列对应六轮 **460,800 bit**、七轮 **534,784 bit** 的暂存峰值。两次都达到各软值的首次消费期限。该暂存和 267 路计算输入的物理资源仍需纳入整核，入口的单元 XSim 尚不能产生业务端口速率。[六轮逐拍占用](../results/wp2-qc-recycling-channel-heads-forced.json) · [七轮逐拍占用](../results/wp2-qc-recycling-channel-heads-adaptive.json)

再把启动控制接入实际接收软值计数，14 次访问的标签流水由硬件自行识别判决所属码字。强制六轮和自适应七轮各运行 **44,266 拍**，从输入计数到 255 次有序空间归还，全部地址、标签和 16,711,680 个软值正确。测试台向自适应控制提供真实接收机记录的内外综合征标志，读地址与启动信号均由 RTL 生成。[六轮准入和读口联合 XSim](../results/wp2-qc-recycling-reader-admitted-forced-xsim.json) · [七轮准入和读口联合 XSim](../results/wp2-qc-recycling-reader-admitted-adaptive-xsim.json)

## 接收层顺序的实验对照

保持线上码字、QC 校验矩阵和 57 个薄 BCH 分量，改变接收端访问 29 层的顺序。原顺序的 32,768 次排程搜索所得最早末次写回仍在第 1,163 拍。另对 4,096 个可变层序方案逐项搜索，所选方案在第 **652 拍**完成写回，独立枚举复核了全部 7,424 个提升校验和 212,480 条边。按九次访问、756 拍回到同一码字槽，留出 104 拍。物理端口分配小计为 **280 URAM、545.5 BRAM36 等效**。该项属于软件排程，完整实现资源和时序另需计量。[原顺序搜索](../results/wp2-qc-recycling-layer-natural-search.json) · [层序及独立边检查](../results/wp2-qc-recycling-layer-permuted-search.json) · [九次访问的端口分配](../results/wp2-qc-recycling-layer9-fabric.json)

在同一个 1.65% 噪声种子 28,570,723 上，自适应模式正确交付 512/512 帧，第六枚码字用满七轮。强制六轮在相同接收软值上仅交付 508/512 帧，4 帧拒收，交付载荷零错。该变更保留为实验候选。36 银行原顺序整链的两项 XSim 记录继续单列。[自适应软件对照](../results/wp2-qc-recycling-layer-awgn-165-witness.json) · [强制六轮软件对照](../results/wp2-qc-recycling-layer-awgn-165-forced-witness.json)

| 新层序，软件 AWGN，自适应七轮 | 正确交付 / 输入帧 | 拒收帧 | 已交付错误位 | 实际总轮数 |
| --- | ---: | ---: | ---: | ---: |
| 1.60% | 32,768 / 32,768 | 0 | 0 | 87,848 |
| 1.65% | 32,768 / 32,768 | 0 | 0 | 93,721 |
| 1.70% | 65,495 / 65,536 | 41 | 0 | 200,438 |

原层序在配对的 1.70% 样本上拒收 32 帧。新层序在这组输入上的净率上界受两项约束。单计协议和 41 帧拒收，上界为 104.220 Gb/s。当前 267 路排程每 84 拍发起三枚码字各一轮，代入 200,438 轮与实际交付位数，算力上界为 **102.813 Gb/s**。1.70% 的 104.23 Gb/s 仍有缺口。指定的 1.65% 和强制六轮业务门禁继续按实际出口握手检查。[1.60% / 1.65% 逐种子结果](../results/wp2-qc-recycling-layer-awgn-160-165.json) · [1.70% 逐种子结果](../results/wp2-qc-recycling-layer-awgn-170.json)

## 267 路后验反馈与首轮读出

原顺序、配对银行的 267 路计算 RTL 已完成原生 XSim。种子 28,570,723 的第 1、6、2 枚码字分别启动，各跑七轮，实际校验更新 155,904 次、逐边比较 **4,462,080 次，零差异**。测试台只在变量首次使用时给入接收软值，随后各轮使用原生 RAM 回读的后验与校验消息。此工况核验计算反馈。[配对银行原生 XSim](../results/wp2-qc-recycling-inner-paired-independent-xsim.json)

新层序的 12 组方案每 1,008 拍回到同一后验槽。启动后 336 拍开始计算，最后一次写回到判决边沿余 15 拍。控制器 XSim 重放独立译码所得的内外综合征标志。在连续 64 个 1.65% 噪声超帧中，16,320 枚码字各退休一次，共发起 93,721 次迭代，等待启动的峰值为 109,840 个双偏振符号。入口实际容量为 229,376 个双偏振符号。[十二组自适应长序列 XSim](../results/wp2-qc-recycling-admission-layer12-single-adaptive-long-xsim.json)

对两个共享提升校验单元的 58 个读引脚逐一固定物理银行，保留原读时刻，单独匹配可移动的写时刻。写入最多推迟 8 拍，原先读侧的 2,451 个 18 位二选一表达式改为直连。软件对 4,462,080 次边更新及 174,336 个外码输入位均核对正确。加入入口与 BCH 后段的硬存储分配小计为 **280 URAM、550 BRAM36 等效**。首轮暂存、综合征汇总和按序输出仍需整核计费。[引脚与物理分配](../results/wp2-qc-recycling-layer12-pinned-fabric.json) · [逐边与末端硬判检查](../results/wp2-qc-recycling-layer12-pinned-awgn.json)

## 复核入口

在仓库根目录运行以下命令。`link-sixbit` 的仿真、强制六轮重放和实现可以使用同一快照内的 RTL 与 ROM。原生运行目录由命令在启动时打印。`--snapshot` 接受该目录的实际路径。所有试验的数值结果与输入 SHA-256 在 `results/`，原生报告、记分器输出和检查点在对应的 `build/` 子目录。

```powershell
python tools/wp2_qc_full.py link-sixbit --words 255
python tools/wp2_qc_full.py link-sixbit-forced --words 255 --snapshot $qcSnapshot
python tools/wp2_qc_full.py link-sixbit-ooc --snapshot $qcSnapshot
python tools/wp2_qc_batch_plan.py
python tools/wp2_qc_storage_cut.py --batch-words 33
python tools/wp2_qc_batch_update.py --words 33
python tools/wp2_qc_full.py strict --words 255 --helper-period 25 --oldest-helper --adaptive-balance
python tools/wp2_qc_link_update.py --six-bit --compact --grouped --pipe-input --ooc
python tools/wp2_qc_scatter.py xsim --helper
python tools/wp2_qc_scatter.py xsim --helper --fold-hard --helper-words 6
python tools/wp2_qc_scatter.py xsim --helper --scan-syndrome --helper-words 6
python tools/wp2_qc_segmented_ports.py xsim
python tools/wp2_qc_segmented_ports.py synth
python tools/wp2_qc_fixed_state.py xsim
python tools/wp2_qc_fixed_state.py ooc
python tools/wp2_qc_fixed_state.py ooc --registered
python tools/wp2_qc_channel_prefetch.py xsim
python tools/wp2_qc_channel_prefetch.py synth
python tools/wp2_qc_channel_prefetch.py ooc
python tools/wp2_qc_fixed_compute.py xsim
python tools/wp2_qc_fixed_compute.py ooc
python tools/wp2_qc_recycling_ports.py xsim
python tools/wp2_qc_recycling_fabric.py
python tools/wp2_qc_recycling_awgn.py
python tools/wp2_qc_recycling_control.py xsim
python tools/wp2_qc_recycling_control.py ooc --logic-rom
python tools/wp2_qc_recycling_inner.py xsim --independent
python tools/wp2_qc_recycling_awgn.py --paired
python tools/wp2_qc_recycling_inner.py xsim --paired
python tools/wp2_qc_recycling_impl.py ooc $cyclicXsimSnapshot
python tools/wp2_qc_cyclic_admission.py --long
python tools/wp2_qc_cyclic_admission.py --long --forced
python tools/wp2_qc_recycling_front.py xsim
python tools/wp2_qc_recycling_front.py ooc
python tools/wp2_qc_channel_reader.py xsim --forced
python tools/wp2_qc_channel_reader.py xsim
python tools/wp2_qc_channel_reader.py xsim --admitted --forced
python tools/wp2_qc_channel_reader.py xsim --admitted
python tools/wp2_qc_channel_reader.py ooc
python tools/wp2_qc_lane.py xsim --six-bit --selected-carry
python tools/wp2_qc_local_endpoints.py synth --sweeps 4
python tools/wp2_qc_release.py --archive
```

放行检查器重新读取输出帧和译码轮数的逐项时间戳，复算速率，再核对实现和仿真的 RTL/ROM 摘要。数字板、光学 ADC 输入、24 小时误码与整板位流属于之后的独立验收阶段。[放行检查器](../tools/wp2_qc_release.py) · [机器可读状态](../results/wp2-qc-full-release.json)
