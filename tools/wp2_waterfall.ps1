# Run from the repository root with Windows PowerShell and the .NET chart library.
Add-Type -AssemblyName System.Windows.Forms.DataVisualization
Add-Type -AssemblyName System.Drawing
$tpc = Get-Content -Raw -Encoding UTF8 -LiteralPath results/wp2-top4-awgn.json | ConvertFrom-Json
$qc = Get-Content -Raw -Encoding UTF8 -LiteralPath results/wp2-qc-awgn.json | ConvertFrom-Json
$chart = New-Object System.Windows.Forms.DataVisualization.Charting.Chart
$chart.Width = 1050
$chart.Height = 610
$chart.BackColor = [Drawing.Color]::White
$area = $chart.ChartAreas.Add('FER')
$area.AxisX.Title = '量化前硬判 BER（%）'
$area.AxisX.Minimum = 1.59
$area.AxisX.Maximum = 1.73
$area.AxisX.Interval = .02
$area.AxisX.IntervalOffset = .01
$area.AxisX.LabelStyle.Format = '0.00'
$area.AxisX.IsStartedFromZero = $false
$area.AxisY.Title = '拒收帧 / 输入帧'
$area.AxisY.IsLogarithmic = $true
$area.AxisY.Minimum = .00001
$area.AxisY.Maximum = 1
$area.AxisY.LabelStyle.Format = '0.###%'
foreach ($axis in @($area.AxisX,$area.AxisY)) {
    $axis.MajorGrid.LineColor = [Drawing.Color]::FromArgb(222,228,233)
    $axis.LineColor = [Drawing.Color]::FromArgb(92,102,112)
    $axis.TitleFont = New-Object Drawing.Font('Microsoft YaHei',11)
    $axis.LabelStyle.Font = New-Object Drawing.Font('Microsoft YaHei',9)
}
$title = $chart.Titles.Add('同一噪声样本上的拒收率')
$title.Font = New-Object Drawing.Font('Microsoft YaHei',17,[Drawing.FontStyle]::Bold)
$legend = $chart.Legends.Add('decoders')
$legend.Docking = 'Bottom'
$legend.Alignment = 'Center'
$legend.Font = New-Object Drawing.Font('Microsoft YaHei',9)
function Add-Curve($label,$hex,$marker,$rows,$isBaseline) {
    $series = $chart.Series.Add($label)
    $series.ChartType = 'Line'
    $series.BorderWidth = 3
    $series.MarkerSize = 9
    $series.MarkerStyle = $marker
    $series.Color = [Drawing.ColorTranslator]::FromHtml($hex)
    foreach ($p in ($rows | Sort-Object target)) {
        $t = $p.totals
        $reject = if ($isBaseline) { $p.baseline_rejected } else { $t.rejected_frames }
        if ($null -eq $reject -or $reject -le 0) { continue }
        $x = 100.0 * $t.hard_errors_before_quantization / $t.coded_bits
        [void]$series.Points.AddXY($x, $reject / [double]$t.frames)
    }
}
$wide = @($tpc.points | Where-Object { $_.schedule -eq '64-64-16-1' })
$narrow = @($tpc.points | Where-Object { $_.schedule -eq '64-32-16-1' })
Add-Curve 'Top-4　64/64/16/1' '#9A4814' 'Circle' $wide $false
Add-Curve 'Top-4　64/32/16/1' '#914F86' 'Square' $narrow $false
Add-Curve 'QC-LDPC + BCH' '#006C87' 'Diamond' $qc.points $false
Add-Curve '原完整 eBCH' '#263544' 'Triangle' $wide $true
$note = $chart.Titles.Add('软件 AWGN　｜　对数轴仅绘出实际观测到拒收的档位，零事件样本见表。')
$note.Docking = 'Bottom'
$note.Font = New-Object Drawing.Font('Microsoft YaHei',9)
$chart.SaveImage((Join-Path (Get-Location) 'docs/WP2-AWGN-waterfall.png'),'Png')
$chart.Dispose()
