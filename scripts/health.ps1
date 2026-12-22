param(
    [string]$BaseUrl = "http://127.0.0.1:8000"
)

$ErrorActionPreference = "Stop"

function Invoke-Json($Path) {
    $response = Invoke-RestMethod -Uri "$BaseUrl$Path" -TimeoutSec 10
    return $response
}

$health = Invoke-Json "/health"
$plugins = Invoke-Json "/v1/plugins"
$licenses = Invoke-Json "/v1/licenses/summary"
$update = Invoke-Json "/v1/system/update?current=0.1.0&platform=web"

[pscustomobject]@{
    Health = $health.status
    Database = $health.database
    Plugins = $plugins.Count
    Licenses = $licenses.total
    CommercialLicenses = $licenses.commercial_use
    LatestVersion = $update.latest
    UpdateAvailable = $update.update_available
} | Format-List
