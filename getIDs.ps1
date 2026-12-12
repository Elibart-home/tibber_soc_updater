# Tibber inloggegevens
$Email = "Tibber inlognaam"
$Password = "Tibber wachtwoord"

# ===== 1. Login (GraphQL API) =====
$loginBody = @{ email = $Email; password = $Password } | ConvertTo-Json
$login = Invoke-RestMethod -Uri "https://app.tibber.com/login.credentials" `
    -Method Post -ContentType "application/json" -Body $loginBody
$token = $login.token
if (-not $token) { throw "Inloggen mislukt: geen token ontvangen." }
Write-Host "Token opgehaald." -ForegroundColor Green

$gqlHeaders = @{ Authorization = "Bearer $token" }

function Invoke-Gql([string]$Query) {
    $body = @{ query = $Query } | ConvertTo-Json -Compress
    $r = Invoke-RestMethod -Uri "https://app.tibber.com/v4/gql" -Method Post `
        -ContentType "application/json" -Headers $gqlHeaders -Body $body
    if ($r.errors) { throw ($r.errors | ConvertTo-Json -Depth 5 -Compress) }
    return $r.data
}

# ===== 2. Homes en geintegreerde auto's =====
$data = Invoke-Gql @"
{
  me {
    homes {
      id
      electricVehicles {
        id
        shortName
        lastSeen
        battery { percent isCharging }
      }
    }
  }
}
"@

Write-Host "`n=== Homes en auto's (electricVehicles) ===" -ForegroundColor Cyan
foreach ($h in $data.me.homes) {
    Write-Host "home_id: $($h.id)"
    foreach ($v in $h.electricVehicles) {
        Write-Host "  vehicle_id: $($v.id)  naam: $($v.shortName)  SoC: $($v.battery.percent)"
    }
}

# ===== 3. Handmatig toegevoegde auto's =====
try {
    $mine = Invoke-Gql "{ me { myVehicles { vehicles { id title } } } }"
    Write-Host "`n=== Handmatige auto's (myVehicles) ===" -ForegroundColor Cyan
    foreach ($v in $mine.me.myVehicles.vehicles) {
        Write-Host "  vehicle_id: $($v.id)  naam: $($v.title)"
    }
} catch {
    Write-Host "myVehicles niet beschikbaar: $($_.Exception.Message)" -ForegroundColor Yellow
}

# ===== 4. Laders (Data API) =====
# ===== Laders (via gizmos) =====
Write-Host "`n=== Laders ===" -ForegroundColor Cyan
$g = Invoke-Gql @"
{ me { homes { id gizmos { ... on Gizmo { id type title } } } } }
"@
foreach ($h in $g.me.homes) {
    foreach ($gizmo in $h.gizmos | Where-Object { $_.type -eq "EV_CHARGER" }) {
        Write-Host "  charger_id: $($gizmo.id)  naam: $($gizmo.title)" -ForegroundColor Green
    }
}