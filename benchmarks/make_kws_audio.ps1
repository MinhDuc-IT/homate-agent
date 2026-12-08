param([string]$OutputDirectory = '.work/kws-corpus')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
    $targetDirectory = (Resolve-Path -LiteralPath $OutputDirectory).Path
    foreach ($voiceLabel in @('David', 'Zira')) {
        $voice = $speech.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Name -like "*$voiceLabel*" } | Select-Object -First 1
        if (-not $voice) { throw "Install an English Windows voice containing '$voiceLabel', or supply your own labeled WAV corpus." }
        $speech.SelectVoice($voice.VoiceInfo.Name)
        foreach ($word in @('Friday', 'Monday', 'ready')) {
            $destination = Join-Path $targetDirectory "$word-$voiceLabel.wav"
            $speech.SetOutputToWaveFile($destination)
            $speech.Speak($word)
            $speech.SetOutputToNull()
        }
    }
} finally { $speech.Dispose() }
