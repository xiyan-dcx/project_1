# run_full_pipeline.ps1
param(
    [Parameter(Mandatory=$true)]
    [string]$EventId  # 例如: 20260128_135949_shutdown13host
)

$ProjectRoot = "C:\Users\86189\Desktop\运维系统"
$EventPath = "data/processed/dbsLogs_nul_cleaned/$EventId"

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "开始完整诊断流程 - 事件: $EventId" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# 步骤1: 解析日志
Write-Host "`n[1/6] 解析日志..." -ForegroundColor Green
uv run python scripts/parse_dbslogs.py `
    --event-dir $EventPath `
    --report experiments/output/parse/reports/dbsLogs_parse_report.$EventId.json `
    --dst-root experiments/output/parse/parsed

# 步骤2: 特征提取
Write-Host "`n[2/6] 特征提取..." -ForegroundColor Green
uv run python scripts/extract_features.py `
    --event-dir experiments/output/parse/parsed/$EventId `
    --report experiments/output/feature-extract/reports/dbsLogs_features_report.$EventId.json

# 步骤3: 构建输入包
Write-Host "`n[3/6] 构建 LLM 输入包..." -ForegroundColor Green
uv run python scripts/build_llm_inputs.py `
    --parsed-event-dir experiments/output/parse/parsed/$EventId `
    --features-report experiments/output/feature-extract/reports/dbsLogs_features_report.$EventId.json `
    --output-dir experiments/output/input-build

# 步骤4: 服务级摘要
Write-Host "`n[4/6] 服务级摘要 (LLM)..." -ForegroundColor Green
uv run python scripts/run_llm_summary.py `
    --input-dir experiments/output/input-build/$EventId `
    --output-dir experiments/output/digest `
    --workers 4

# 步骤5: 主机级分析
Write-Host "`n[5/6] 主机级分析 (LLM)..." -ForegroundColor Green
uv run python scripts/run_device_analysis.py `
    --digest-dir experiments/output/digest/$EventId `
    --output-dir experiments/output/device-analysis `
    --workers 3

# 步骤6: 事件级诊断
Write-Host "`n[6/6] 事件级诊断 (LLM)..." -ForegroundColor Green
uv run python scripts/run_event_diagnosis.py `
    --device-analysis-dir experiments/output/device-analysis/$EventId `
    --output-dir experiments/output/event-diagnosis

Write-Host "`n=========================================" -ForegroundColor Cyan
Write-Host "诊断完成！结果位置:" -ForegroundColor Cyan
Write-Host "  - JSON: experiments/output/event-diagnosis/$EventId/event_diagnosis.json" -ForegroundColor Yellow
Write-Host "  - Markdown: experiments/output/event-diagnosis/$EventId/event_diagnosis.md" -ForegroundColor Yellow
Write-Host "=========================================" -ForegroundColor Cyan