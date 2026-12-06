$ErrorActionPreference = "Stop"
$BaseUrl = "http://localhost:8000"

# Test credentials (kept local; never printed)
$Primary = @{
    identifier = "phase10test"
    password = "Phase10Test!2026"
}

$Peer = @{
    username = "phase10peer"
    email = "phase10peer@example.com"
    password = "Phase10Peer!2026Secure"
}

function Api {
    param(
        [string]$Method,
        [string]$Path,
        [string]$Token,
        $Body
    )

    $headers = @{}
    if ($Token) {
        $headers["Authorization"] = "Bearer $Token"
    }

    $params = @{
        Uri = "$BaseUrl$Path"
        Method = $Method
        Headers = $headers
        ErrorAction = "Stop"
    }

    if ($null -ne $Body) {
        $params["ContentType"] = "application/json"
        $params["Body"] = ($Body | ConvertTo-Json -Depth 20)
    }

    Invoke-RestMethod @params
}

function Login {
    param($Credentials)

    $result = Api POST "/api/v1/auth/login" "" @{
        identifier = $Credentials.identifier
        password = $Credentials.password
    }

    if ($result.access_token) { return $result.access_token }
    if ($result.tokens.access_token) { return $result.tokens.access_token }

    throw "Login succeeded but access_token field was not found."
}

function Get-Me {
    param([string]$Token)
    Api GET "/api/v1/auth/me" $Token $null
}

function Register-Or-LoginPeer {
    try {
        Api POST "/api/v1/auth/register" "" $Peer | Out-Null
        Write-Host "[PASS] Peer account registered" -ForegroundColor Green
    }
    catch {
        Write-Host "[INFO] Peer registration may already exist; attempting login"
    }

    $peerToken = Login @{
        identifier = $Peer.username
        password = $Peer.password
    }

    return @{
        Token = $peerToken
        Me = (Get-Me $peerToken)
    }
}

Write-Host "`n=== PHASE 10 MESSAGING INTEGRATION ===" -ForegroundColor Cyan

# 1. Login primary
$primaryToken = Login $Primary
$primaryMe = Get-Me $primaryToken
Write-Host "[PASS] Primary login and /auth/me" -ForegroundColor Green

# 2. Ensure second user
$peer = Register-Or-LoginPeer
$peerMe = $peer.Me
Write-Host "[PASS] Peer authentication and identity lookup" -ForegroundColor Green

if (-not $primaryMe.id -or -not $peerMe.id) {
    throw "Could not resolve both user UUIDs."
}

if ($primaryMe.id -eq $peerMe.id) {
    throw "Primary and peer resolved to the same user."
}

# 3. Create direct conversation
$direct = Api POST "/api/v1/conversations/direct" $primaryToken @{
    recipient_id = $peerMe.id
}

$directId = $direct.id
if (-not $directId) { $directId = $direct.conversation_id }
if (-not $directId) {
    $direct | ConvertTo-Json -Depth 10
    throw "Could not identify direct conversation ID in response."
}
Write-Host "[PASS] Direct conversation created" -ForegroundColor Green

# 4. Send a uniquely identifiable message
$clientMessageId = [guid]::NewGuid().ToString()
$messageContent = "Phase10 integration verification $clientMessageId"

$sent = Api POST "/api/v1/conversations/$directId/messages" $primaryToken @{
    client_message_id = $clientMessageId
    content = $messageContent
}
Write-Host "[PASS] Message POST accepted" -ForegroundColor Green

# 5. Read message history and verify content
$history = Api GET "/api/v1/conversations/$directId/messages?limit=100" $primaryToken $null

$items = @()
if ($history -is [array]) {
    $items = $history
} elseif ($history.items) {
    $items = @($history.items)
} elseif ($history.messages) {
    $items = @($history.messages)
} else {
    $items = @($history)
}

$found = $items | Where-Object {
    $_.content -eq $messageContent -or
    $_.client_message_id -eq $clientMessageId
}

if (-not $found) {
    $history | ConvertTo-Json -Depth 10
    throw "Sent message was not found in conversation history."
}
Write-Host "[PASS] Message persisted and retrieved" -ForegroundColor Green

# 6. Retry identical message ID (idempotency probe)
try {
    $retry = Api POST "/api/v1/conversations/$directId/messages" $primaryToken @{
        client_message_id = $clientMessageId
        content = $messageContent
    }
    Write-Host "[INFO] Duplicate retry returned success (checking history)"
}
catch {
    Write-Host "[INFO] Duplicate retry rejected by API; checking original remains"
}

$history2 = Api GET "/api/v1/conversations/$directId/messages?limit=100" $primaryToken $null
$items2 = @()
if ($history2 -is [array]) {
    $items2 = $history2
} elseif ($history2.items) {
    $items2 = @($history2.items)
} elseif ($history2.messages) {
    $items2 = @($history2.messages)
} else {
    $items2 = @($history2)
}

$matching = @($items2 | Where-Object {
    $_.client_message_id -eq $clientMessageId -or
    $_.content -eq $messageContent
})

if ($matching.Count -eq 1) {
    Write-Host "[PASS] Idempotency probe: exactly one matching message" -ForegroundColor Green
} elseif ($matching.Count -gt 1) {
    Write-Host "[WARN] Duplicate message appears more than once; investigate idempotency" -ForegroundColor Yellow
} else {
    Write-Host "[WARN] Message not visible after retry; inspect response shape" -ForegroundColor Yellow
}

# 7. Create group with peer as participant
$group = Api POST "/api/v1/conversations/group" $primaryToken @{
    title = "Phase 10 Integration Group"
    participant_ids = @($peerMe.id)
}

$groupId = $group.id
if (-not $groupId) { $groupId = $group.conversation_id }

if ($groupId) {
    Write-Host "[PASS] Group conversation created" -ForegroundColor Green
} else {
    $group | ConvertTo-Json -Depth 10
    Write-Host "[WARN] Group response did not expose a recognized ID" -ForegroundColor Yellow
}

# 8. Conversation list check
$conversations = Api GET "/api/v1/conversations?limit=50&offset=0" $primaryToken $null
Write-Host "[PASS] Conversation listing endpoint responded" -ForegroundColor Green

Write-Host "`n=== PHASE 10 WORKFLOW COMPLETE ===" -ForegroundColor Cyan
Write-Host "Direct conversation and message workflow exercised."
Write-Host "No access tokens were printed."
