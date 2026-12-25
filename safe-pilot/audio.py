"""Voice + timeline + sound. Put your own voice/01.mp3 ... voice/10.mp3 (or .wav) to replace the draft voice."""
import json,subprocess,os,glob
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter,sosfilt
SR=48000; rng=np.random.default_rng(4)
def load(p):
    r=subprocess.run(['ffmpeg','-v','error','-i',p,'-af','silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse','-ac','1','-ar',str(SR),'-f','f32le','-'],capture_output=True,check=True)
    a=np.frombuffer(r.stdout,np.float32).copy(); return a/max(1e-6,abs(a).max())*.8
lines=json.load(open('script.json')); t=0.5; clips=[]; draft=False
for l in lines:
    own=[p for p in glob.glob(f"voice/{l['id']}.*") if p.endswith(('.mp3','.wav','.m4a'))]
    if own: p=own[0]
    else:
        draft=True; p=f"build/{l['id']}.wav"
        subprocess.run(['pico2wave','-l','en-US','-w',p,f"<speed level='94'><pitch level='84'>{l['text']}</pitch></speed>"],check=True)
    a=load(p); l['start']=round(t,3); l['voice']=round(len(a)/SR,3); clips.append((t,a))
    l['end']=round(t+len(a)/SR+.35+l.get('tail',0),3); t=l['end']
lines[0]['start_scene']=0
json.dump({'duration':round(t,3),'draft':draft,'lines':lines},open('build/timeline.json','w'),indent=1)
N=int(t*SR)+SR; V=np.zeros(N); M=np.zeros(N); F=np.zeros(N)
def put(b,at,a,g=1):
    i=int(at*SR); a=a[:max(0,N-i)]; b[i:i+len(a)]+=a*g
for s,a in clips: put(V,s,a)
def lp(a,f): return sosfilt(butter(2,f,'low',fs=SR,output='sos'),a)
def hp(a,f): return sosfilt(butter(2,f,'high',fs=SR,output='sos'),a)
def tick(hi):
    n=int(.05*SR); x=np.arange(n)/SR
    return (np.sin(2*np.pi*hi*x)+.6*hp(rng.normal(size=n),2500))*np.exp(-x*130)
def thunk(f=70,d=.5):
    n=int(d*SR); x=np.arange(n)/SR
    return np.sin(2*np.pi*f*x*np.exp(-x*1.5))*np.exp(-x*9)+.5*sum(np.sin(2*np.pi*q*x)*np.exp(-x*(14+k*6)) for k,q in enumerate((410,733,1190)))/3+.4*lp(rng.normal(size=n),1800)*np.exp(-x*45)
def slide(d):
    n=int(d*SR); return lp(hp(rng.normal(size=n),300),1500)*np.sin(np.linspace(0,np.pi,n))
S={l['scene']:l for l in lines}
# pad: slow minor chords, original
x=np.arange(N)/SR
for k in range(int(t/6)+2):
    root=[55,43.65,65.41,49][k%4]; n=int(7.5*SR); y=np.arange(n)/SR; e=np.clip(y/2,0,1)*np.clip((7.5-y)/2,0,1)
    for m,g in((1,1),(1.5,.5),(2,.5),(2.4 if k%4==0 else 2.52,.35),(3,.25),(4,.12)):
        for dt in(-.25,.3): put(M,k*6,np.sin(2*np.pi*(root*m+dt)*y+m)*e*g)
M=lp(M,900)
for k in range(int(t*2)): put(F,k*.5,tick(2300 if k%2 else 1800),.10 if S['wind']['start']<k*.5<S['three']['end'] else .05)
def ev(sc,fr,a,g): l=S[sc]; put(F,l['start']+fr*(l['end']-l['start']),a,g)
ev('raid2',.55,thunk(48,1.2),.5)
ev('inside',.55,slide(1.2),.25); ev('bar',.12,thunk(),.7)
for f in(.18,.32,.46): 
    for j in range(5): ev('wind',f+j*.018,tick(900+60*j),.3)
ev('wind',.72,thunk(45,1.1),.9); ev('wind',.90,thunk(120,.3),.5)
ev('night',.80,thunk(),.9); ev('night',.88,thunk(80),.5)
ev('morning',.50,thunk(150,.3),.6); ev('morning',.72,slide(1.3),.4); ev('morning',.90,thunk(60,.8),.6)
ev('three',.80,thunk(150,.3),.6); ev('end',.32,slide(2.2),.3); ev('end',.62,thunk(48,1.4),.5)
env=np.convolve(np.abs(V[::480]),np.ones(40)/40,'same'); duck=1-.45*np.clip(np.interp(np.arange(N),np.arange(len(env))*480,env)*8,0,1)
mix=V*.9+M/np.abs(M).max()*.20*duck+F*.45*duck
mix=mix[:int(t*SR)]; mix[-SR:]*=np.linspace(1,0,SR); mix=np.tanh(mix)
wavfile.write('build/mix.wav',SR,(mix/np.abs(mix).max()*.89*32767).astype(np.int16))
def ts(s): return f"{int(s//3600):02}:{int(s//60)%60:02}:{int(s)%60:02},{int(s%1*1000):03}"
open('build/subtitles.srt','w').write('\n'.join(f"{i+1}\n{ts(l['start'])} --> {ts(l['start']+l['voice'])}\n{l['text']}\n" for i,l in enumerate(lines)))
print(t,[(l['scene'],l['start'],l['end']) for l in lines])
