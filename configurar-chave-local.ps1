# Configura uma chave local comum ao Java e Python, sem gravá-la nos repositórios.
$ErrorActionPreference = 'Stop'
$chave = [Environment]::GetEnvironmentVariable('RAG_API_KEY', 'User')
if ([string]::IsNullOrWhiteSpace($chave)) {
    if (-not [string]::IsNullOrWhiteSpace($env:RAG_API_KEY)) { $chave = $env:RAG_API_KEY }
    else {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes); $chave = [Convert]::ToBase64String($bytes) } finally { $rng.Dispose() }
    }
    [Environment]::SetEnvironmentVariable('RAG_API_KEY', $chave, 'User')
}
$env:RAG_API_KEY = $chave
Remove-Variable chave
Write-Host 'Chave local configurada. Feche e reabra a IDE e os terminais antes de iniciar Java e Python.'
