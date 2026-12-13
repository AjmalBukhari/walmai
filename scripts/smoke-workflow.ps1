$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000/v1/walmai'
$wf = @{ name = 'smoke2'; steps = @(
  @{ type = 'tool'; tool = 'calculator'; args = '{"expression": "6*7"}'; output_key = 'math' },
  @{ type = 'condition'; expr = "math == '42.0'"; output_key = 'passed' }
) } | ConvertTo-Json -Depth 5
$created = Invoke-RestMethod -Uri "$base/workflows" -Method Post -Body $wf -ContentType 'application/json'
$run = Invoke-RestMethod -Uri "$base/workflows/$($created.workflow.id)/run" -Method Post -Body '{}' -ContentType 'application/json'
Write-Output "run ok=$($run.ok)"
foreach ($s in $run.steps) { Write-Output ("  [{0}] ok={1} :: {2}" -f $s.type, $s.ok, $s.detail) }
Write-Output ("context: " + ($run.context | ConvertTo-Json -Compress))
Invoke-RestMethod -Uri "$base/workflows/$($created.workflow.id)" -Method Delete | Out-Null
Write-Output 'cleaned up'