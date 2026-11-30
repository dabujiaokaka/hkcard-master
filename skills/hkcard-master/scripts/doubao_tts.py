"""Doubao TTS adapter. Credentials stay in a local file; never logged."""
import argparse
import base64
import json
import os
import sys
import uuid
import wave
import urllib.request
import urllib.error
from pathlib import Path

URL = 'https://openspeech.bytedance.com/api/v3/tts/unidirectional'

def load_key(path):
    raw = Path(path).read_text(encoding='utf-8-sig').strip()
    try:
        obj = json.loads(raw)
        key = obj if isinstance(obj, str) else obj.get('api_key', obj.get('APIkey', ''))
    except (ValueError, AttributeError):
        key = raw.strip('\"\'')
    if not key or any(c.isspace() for c in key):
        raise ValueError('Key file must contain only the API key or a JSON api_key field.')
    return key

def synthesize(text, output, cfg):
    if output.exists():
        raise ValueError('Output already exists; choose a new version.')
    if not text.strip():
        raise ValueError('Empty narration')
    key = os.environ.get('DOUBAO_API_KEY') or load_key(cfg['key_file'])
    payload = {'user': {'uid': 'hkcard-master'}, 'req_params': {
        'text': text, 'speaker': cfg['speaker'], 'audio_params': {
            'format': 'pcm', 'sample_rate': 24000, 'speech_rate': 0,
            'enable_subtitle': True}}}
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), headers={
        'Content-Type': 'application/json', 'X-Api-Key': key,
        'X-Api-Resource-Id': cfg['resource_id'], 'X-Api-Request-Id': str(uuid.uuid4())})
    pcm = bytearray()
    sentences = []
    done = False
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            for line in response:
                if not line.strip():
                    continue
                obj = json.loads(line)
                code = obj.get('code')
                if code not in (0, 20000000):
                    raise RuntimeError('Doubao error code ' + str(code) + ': ' + str(obj.get('message', '')).replace(key, '[redacted]'))
                if obj.get('data'):
                    pcm.extend(base64.b64decode(obj['data'], validate=True))
                if obj.get('sentence'):
                    sentences.append(obj['sentence'])
                if code == 20000000:
                    done = True
                    break
    except urllib.error.HTTPError as e:
        detail = e.read(4096).decode('utf-8', errors='replace').replace(key, '[redacted]')
        raise RuntimeError(f'Doubao HTTP {e.code}: {detail}') from None
    if not done or not pcm or len(pcm) % 2:
        raise RuntimeError('Incomplete or invalid audio; no final file written.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), 'wb') as f:
        f.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        f.writeframes(pcm)
    meta = {'provider': 'doubao', 'speaker': cfg['speaker'], 'resource_id': cfg['resource_id'],
            'duration': len(pcm)/48000, 'sentences': sentences}
    output.with_suffix('.timestamps.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    return meta

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', default=str(Path.home()/'.codex'/'hkcard-doubao.local.json'))
    p.add_argument('--style', required=True, choices=['light-editorial', 'blue-gold'])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--text-file')
    g.add_argument('--scenes')
    p.add_argument('--approval')
    p.add_argument('--out', required=True)
    a = p.parse_args()
    cfg = json.loads(Path(a.config).read_text(encoding='utf-8-sig'))
    if 'styles' not in cfg or a.style not in cfg['styles']:
        raise ValueError('Requested video style has no voice configuration.')
    cfg.update(cfg['styles'][a.style])
    out = Path(a.out).resolve()
    if a.text_file:
        print(json.dumps(synthesize(Path(a.text_file).read_text(encoding='utf-8-sig'), out, cfg), ensure_ascii=False))
        return
    import narration
    scenes = narration.scenes_at(a.scenes)
    if not a.approval:
        raise ValueError('Confirmed script approval is required for full generation.')
    approval = narration.read(a.approval)
    if approval.get('status') != 'approved' or approval.get('script_sha256') != narration.digest(scenes) or not approval.get('user_confirmation'):
        raise ValueError('Approval must match the current script; no requests sent.')
    out.mkdir(parents=True, exist_ok=False)
    for i, scene in enumerate(scenes, 1):
        audio = out / f'{i:02d}-doubao.wav'
        synthesize(scene['text'], audio, cfg)
        scene['audio'] = str(audio)
    imported = out/'doubao-scenes.json'
    narration.write(imported, {'scenes': scenes})
    narration.build(argparse.Namespace(scenes=str(imported), approval=a.approval,
        out=str(out/'aligned'), provider='import', voice='', rate=''))
    manifest = out/'aligned'/'配音时间轴.json'
    data = narration.read(manifest)
    data.update(provider='doubao', voice=cfg['speaker'], rate='original', resource_id=cfg['resource_id'])
    narration.write(manifest, data)

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
