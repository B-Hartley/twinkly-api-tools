#!/usr/bin/env python3
"""Build private, browser-only previews from a previously downloaded cloud catalogue.
Requires Pillow; optional FFmpeg for video effects. No account or device calls.
"""
import argparse, base64, json, re, shutil, subprocess, tempfile, time, uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler
from PIL import Image, ImageSequence

HOST='twinkly-effects.s3.amazonaws.com'
MAX=32*1024*1024
NAMES=['Bright Tribe','Bright Twinkle','Candy Cane','Christmas Auror','Christmas Spirit','Chroma Falls','Diamonds','Eclipse','England Flag','Hypno Vibe','Night Sky','Prism Stripes','Rainbow Rain','UpDown','Vertical Flag']
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args): return None

def download(url):
    u=urlsplit(url)
    if u.scheme!='https' or u.netloc!=HOST: raise ValueError('unapproved asset host')
    with build_opener(NoRedirect()).open(url,timeout=25) as r:
        data=r.read(MAX+1)
    if len(data)>MAX: raise ValueError('asset too large')
    return data

def gif_frames(path):
    with Image.open(path) as im:
        w,h=im.size
        if w*h>65536 or im.n_frames>1800: raise ValueError('preview too large')
        frames=[]; durations=[]
        for frame in ImageSequence.Iterator(im):
            frames.append(frame.convert('RGB').tobytes()); durations.append(max(10,int(frame.info.get('duration',100))))
    return w,h,frames,durations

def video_frames(path):
    if not shutil.which('ffmpeg'): raise ValueError('FFmpeg unavailable')
    result=subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','1','-i',str(path),'-an','-t','60','-vf','fps=12,scale=64:64:force_original_aspect_ratio=decrease,pad=64:64:(ow-iw)/2:(oh-ih)/2','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True,timeout=90,check=True)
    raw=result.stdout; size=64*64*3
    if not raw or len(raw)%size: raise ValueError('invalid video frames')
    return 64,64,[raw[i:i+size] for i in range(0,len(raw),size)],[1000/12]*(len(raw)//size)

def build(e,root,private,local=None):
    ident=str(uuid.UUID(e['uuid'])); name=e['name']; kind=e['type']; mode=e.get('geometryType','2d')
    src=e.get('content',{}).get('url'); suffix=Path(urlsplit(src or '').path).suffix.lower()
    if suffix not in ('.native','.json','.js','.mp4','.mov','.gif','.png','.jpg','.jpeg'): suffix='.bin'
    source=private/(ident+suffix)
    if not source.exists() and src:
        try:
            if local and name=='Eclipse' and (local/'Eclipse.native').exists(): source.write_bytes((local/'Eclipse.native').read_bytes())
            else: source.write_bytes(download(src))
        except Exception as exc: print(name,'source:',type(exc).__name__)
    frames=None; method='official GIF approximation'; chosen=None
    if kind=='MEDIA' and source.exists() and suffix in ('.mp4','.mov'):
        try: frames=video_frames(source); method='source video approximation'; chosen='2d'
        except Exception as exc: print(name,'video fallback:',type(exc).__name__)
    if frames is None:
        for m in dict.fromkeys([mode,'2d','3d','linear']):
            url=e.get('previews',{}).get(m,{}).get('RGBW',{}).get('animated')
            if not url: continue
            path=private/(ident+'-'+m+'.gif')
            try:
                if not path.exists():
                    if local and name=='Eclipse' and (local/f'Eclipse-{m}.gif').exists(): path.write_bytes((local/f'Eclipse-{m}.gif').read_bytes())
                    else: path.write_bytes(download(url))
                frames=gif_frames(path); chosen=m; break
            except Exception as exc: print(name,m,type(exc).__name__)
    if frames is None: return None
    w,h,raw,durations=frames
    asset={'width':w,'height':h,'durations_ms':durations,'rgb':base64.b64encode(b''.join(raw)).decode('ascii')}
    filename=ident+'.json'; (root/filename).write_text(json.dumps(asset,separators=(',',':')),encoding='utf-8')
    return {'id':ident,'name':name,'kind':kind,'method':method,'geometry':chosen,'file':filename,'duration_ms':sum(durations),'frames':len(raw)}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('catalogue',type=Path); p.add_argument('--output',type=Path,default=Path('cloud-audits/preview-cache')); p.add_argument('--all',action='store_true'); p.add_argument('--effect'); p.add_argument('--local-assets',type=Path); a=p.parse_args()
    effects=json.loads(a.catalogue.read_text(encoding='utf-8'))['effects']; root=a.output/'public'; private=a.output/'private'; root.mkdir(parents=True,exist_ok=True); private.mkdir(parents=True,exist_ok=True)
    entries=[]
    for e in effects:
        if 'RGBW' not in e.get('ledProfiles',[]): continue
        name=e['name'].casefold()
        if a.effect and name!=a.effect.casefold(): continue
        if not a.effect and not a.all and not any(name==n.casefold() or (n=='Christmas Auror' and name=='christmas aurora') for n in NAMES): continue
        try:
            entry=build(e,root,private,a.local_assets)
            if entry: entries.append(entry); print(entry['name'],entry['method'],entry['frames'])
        except Exception as exc: print(e['name'],'failed',type(exc).__name__)
    (root/'index.json').write_text(json.dumps({'version':1,'effects':entries},indent=2),encoding='utf-8'); print('Public preview files:',root,'; private sources:',private,'; entries:',len(entries))
if __name__=='__main__': main()
