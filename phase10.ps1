$ErrorActionPreference = "Stop"
$BaseUrl = "http://localhost:8000"

Write-Host "`n=== DEN DEN CONNECT | PHASE 10 ===" -ForegroundColor Cyan

# Health
$health = Invoke-RestMethod "$BaseUrl/health"
Write-Host "[PASS] API Health: $($health.status)" -ForegroundColor Green

# OpenAPI discovery
$openapi = Invoke-RestMethod "$BaseUrl/openapi.json"
Write-Host "`n=== Available API Endpoints ===" -ForegroundColor Cyan

$openapi.paths.PSObject.Properties | ForEach-Object {
    $path = $_.Name
    $_.Value.PSObject.Properties | ForEach-Object {
        Write-Host "$($_.Name.ToUpper()) $path"
    }
}

# Redis
Write-Host "`n=== Redis ===" -ForegroundColor Cyan
docker exec docker-redis-1 redis-cli PING

# PostgreSQL
Write-Host "`n=== PostgreSQL ===" -ForegroundColor Cyan
docker exec docker-postgres-1 psql -U denden_user -d denden_connect -c "SELECT current_database(), current_user;"

Write-Host "`n=== Discovery Complete ===" -ForegroundColor Green
