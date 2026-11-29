"""The robot narrator: each power-up's name, spoken, then put through a robot voice.
-> assets/audio/sfx/voice_<kind>_0.wav   (python tools/make_voice.py)

Speech comes from Windows' built-in voice (System.Speech, via PowerShell), so this runs on Windows; the
finished files are committed with the other sounds, so players on any system just hear them. The robot is
plain DSP: deepened a little, ring-modulated (that metallic buzz), a short metal-box comb echo, band-limited
like a cheap speaker and bit-crushed to match the rest of the game's 16-bit grit."""
import os
import sys
import subprocess
import tempfile
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dsp import SR, lp, hp, crush, normalize, fade_out, write  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "game"))
OUT = os.path.join(ROOT, "assets", "audio", "sfx")

# what the narrator says for each power-up (its on-screen title, spelled for the speech engine)
SAY = {"overdrive": "Overdrive!!", "berserk": "Berserk!!", "haste": "Haste!!", "aegis": "Aegis!!", "leech": "Blood pact!!",
       "multishot": "Multi shot!!", "infinite": "Bottomless!!", "graft": "Bone graft!!", "calibrate": "Calibration!!"}
VOICE = "Microsoft David Desktop"


def speak(text, path):
    """Say it like a game-show announcer: quicker, higher, emphatic (SSML prosody / emphasis)."""
    ssml = ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            '<prosody rate="+15%%" pitch="+30%%" volume="x-loud"><emphasis level="strong">%s</emphasis></prosody></speak>' % text)
    ps = ("Add-Type -AssemblyName System.Speech; "
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "try { $s.SelectVoice('%s') } catch {}; "
          "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, "
          "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
          "$s.SetOutputToWaveFile('%s', $f); $s.SpeakSsml('%s'); $s.Dispose()" % (VOICE, path.replace("'", "''"), ssml.replace("'", "''")))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True)


def read_wav(path):
    import wave
    with wave.open(path, "rb") as w:
        sr, n = w.getframerate(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float64) / 32768.0
    return x, sr


def robot(x, sr):
    deepen = 1.0                                              # (was 0.88 - slower and deeper read as bored)
    n = int(len(x) / deepen * SR / sr)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    nz = np.nonzero(np.abs(y) > 0.01)[0]                      # trim the silence round it
    if len(nz):
        y = y[max(0, nz[0] - int(0.01 * SR)): nz[-1] + int(0.05 * SR)]
    t = np.arange(len(y)) / SR
    y = 0.45 * y + 0.75 * y * np.sin(2 * np.pi * 62 * t)      # ring modulation: the metallic robot buzz
    d = int(0.011 * SR)                                       # a short comb: speaking from inside a tin can
    out = np.copy(y)
    for k in range(1, 4):
        out[d * k:] += y[:-d * k] * (0.45 ** k)
    out = hp(lp(out, 5600), 180)                              # a small speaker
    out = np.tanh(3.0 * out / (np.max(np.abs(out)) + 1e-9))  # squash it: much louder, punchier, like a hyped announcer
    out = crush(out, 9, 2)
    tail = np.zeros(int(0.12 * SR))
    return normalize(fade_out(np.concatenate([out, tail]), 0.05), 0.98)


def main():
    import weapons as WP
    missing = [k for k in WP.BUFFS if k not in SAY]
    if missing:
        print("no narration written for:", missing)
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="voice_")
    for kind, text in SAY.items():
        raw = os.path.join(tmp, kind + ".wav")
        speak(text, raw)
        x, sr = read_wav(raw)
        y = robot(x, sr)
        write(os.path.join(OUT, "voice_%s_0.wav" % kind), y)
        print("  voice_%s: \"%s\" (%.2f s)" % (kind, text, len(y) / SR))


if __name__ == "__main__":
    main()
