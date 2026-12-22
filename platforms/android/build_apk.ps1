param(
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$Out = "",
    [string]$Keystore = "",
    [string]$StorePass = "rd-dev",
    [string]$KeyPass = "rd-dev",
    [string]$Alias = "rd"
)

$ErrorActionPreference = "Stop"
$project = $PSScriptRoot
$env:JAVA_HOME = $JavaHome

if (-not $Sdk) { $Sdk = Join-Path $env:LOCALAPPDATA "Android\Sdk" }
if (-not $JavaHome) { throw "JAVA_HOME is required (JDK 17)." }
if (-not (Test-Path -LiteralPath (Join-Path $JavaHome "bin\javac.exe"))) {
    throw "javac not found under JAVA_HOME: $JavaHome"
}
if (-not (Test-Path -LiteralPath (Join-Path $Sdk "platforms"))) {
    throw "Android SDK not found: $Sdk"
}

$buildTools = Get-ChildItem (Join-Path $Sdk "build-tools") -Directory |
    Sort-Object Name -Descending | Select-Object -First 1
if (-not $buildTools) { throw "No Android build-tools installed." }
$platforms = Get-ChildItem (Join-Path $Sdk "platforms") -Directory |
    Sort-Object Name -Descending
$androidJar = Join-Path $platforms[0].FullName "android.jar"
if (-not (Test-Path -LiteralPath $androidJar)) { throw "android.jar not found." }

$work = Join-Path $project "build"
$classes = Join-Path $work "classes"
$dex = Join-Path $work "dex"
$gen = Join-Path $work "gen"
$resZip = Join-Path $work "res.zip"
$unsigned = Join-Path $work "unsigned.apk"
$aligned = Join-Path $work "aligned.apk"
if (-not $Out) { $Out = Join-Path $work "rd-android-debug.apk" }

if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path $classes, $dex, $gen | Out-Null

Write-Host "Using $($buildTools.FullName)"
Write-Host "Using $androidJar"

$javaFiles = Get-ChildItem (Join-Path $project "java") -Recurse -Filter *.java |
    ForEach-Object { $_.FullName }
& (Join-Path $JavaHome "bin\javac.exe") `
    -encoding UTF-8 -source 8 -target 8 `
    -bootclasspath $androidJar -d $classes $javaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed." }

$classFiles = Get-ChildItem $classes -Recurse -Filter *.class | ForEach-Object { $_.FullName }
& (Join-Path $buildTools.FullName "d8.bat") `
    --lib $androidJar --min-api 26 --output $dex $classFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed." }

& (Join-Path $buildTools.FullName "aapt2.exe") compile `
    --dir (Join-Path $project "res") -o $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed." }

& (Join-Path $buildTools.FullName "aapt2.exe") link `
    -o $unsigned -I $androidJar `
    --manifest (Join-Path $project "AndroidManifest.xml") `
    -R $resZip --java $gen `
    --min-sdk-version 26 --target-sdk-version 34 `
    --version-code 1 --version-name 0.1.0 --auto-add-overlay
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed." }

& (Join-Path $JavaHome "bin\jar.exe") uf $unsigned -C $dex classes.dex
if ($LASTEXITCODE -ne 0) { throw "adding classes.dex failed." }

& (Join-Path $buildTools.FullName "zipalign.exe") -f 4 $unsigned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed." }

if (-not $Keystore) { $Keystore = Join-Path $project "debug.keystore" }
if (-not (Test-Path -LiteralPath $Keystore)) {
    & (Join-Path $JavaHome "bin\keytool.exe") -genkeypair `
        -keystore $Keystore -alias $Alias -keyalg RSA -keysize 2048 -validity 10000 `
        -storepass $StorePass -keypass $KeyPass `
        -dname "CN=Residential Design Dev, OU=Local, O=Residential Design, L=Local, S=Local, C=CN"
    if ($LASTEXITCODE -ne 0) { throw "keytool failed." }
}

& (Join-Path $buildTools.FullName "apksigner.bat") sign `
    --ks $Keystore --ks-key-alias $Alias `
    --ks-pass "pass:$StorePass" --key-pass "pass:$KeyPass" `
    --out $Out $aligned
if ($LASTEXITCODE -ne 0) { throw "apksigner failed." }

& (Join-Path $buildTools.FullName "apksigner.bat") verify $Out
if ($LASTEXITCODE -ne 0) { throw "APK signature verification failed." }

Write-Host "APK: $Out"
