#!/usr/bin/env python3
"""YARQA / Argo teaching pilot: strict public-source lookup, not an attention evaluation.
Python 3; requires numpy and netCDF4. Run with --fetch to obtain exact pinned bytes.
"""
import argparse, hashlib, json, math, pathlib, urllib.request
from collections import Counter
import numpy as np
from netCDF4 import Dataset, num2date

ROOT = 'https://data-argo.ifremer.fr/dac/coriolis/1900379/profiles/'
PINS = {
 'D1900379_001.nc':'b3b9678d9dc45e4d92ae965d59d346a4534324cf2cc1b67a0d22f8e28597d1d2',
 'D1900379_002.nc':'9f57afab6980b3c701f8cfea0c296caa8a5a7d5af943ecbf814d604513a29bb2',
 'D1900379_010.nc':'e19401c27518989de573e2e6474c510c73b6e4e203e1227748bb24152b1519a0',
 'D1900379_020.nc':'4b901ec391f9ba86f7bdce09cd0b9e97c9f3207e1dd286583d69ac9aa9a5ea97',
 'D1900379_050.nc':'1debac80d78f08849672eafd0634b6a3ea8673dabd7d04c017d54ebcb0638c92',
}
VARIABLES = ('PRES','TEMP','PSAL')
UNITS = {'PRES':'decibar','TEMP':'degree_Celsius','PSAL':'psu'}
def sha(b): return hashlib.sha256(b).hexdigest()
def canonical(o): return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def scalar(v):
 if np.ma.is_masked(v): raise ValueError('masked')
 if hasattr(v,'item'): v=v.item()
 if isinstance(v,(bytes,np.bytes_)): return v.decode('ascii')
 x=float(v)
 if not math.isfinite(x): raise ValueError('nonfinite')
 return x

def replay(path):
 name=path.name
 if name not in PINS: raise ValueError('source not in pinned teaching set')
 raw=path.read_bytes()
 if sha(raw)!=PINS[name]: raise ValueError('source bytes differ from frozen SHA-256')
 with Dataset(path) as ds:
  if len(ds.dimensions['N_PROF'])<1: raise ValueError('no profiles')
  mode=scalar(ds['DATA_MODE'][0]); position_qc=scalar(ds['POSITION_QC'][0]); time_qc=scalar(ds['JULD_QC'][0]); levels=len(ds.dimensions['N_LEVELS'])
  coords={k:scalar(ds[k][0]) for k in ('LATITUDE','LONGITUDE','JULD')}
  if not(-90<=coords['LATITUDE']<=90 and -180<=coords['LONGITUDE']<=180): raise ValueError('invalid coordinates')
  rejects=Counter(); eligible=[]
  for i in range(levels):
   reasons=[]; measurement={}
   if mode!='D' or position_qc!='1' or time_qc!='1': reasons.append('profile_qc_or_mode')
   for k in VARIABLES:
    v=ds[k+'_ADJUSTED']; e=ds[k+'_ADJUSTED_ERROR']; q=ds[k+'_ADJUSTED_QC']
    if v.units!=UNITS[k] or e.units!=UNITS[k]: reasons.append(k+'_units')
    try:
     if scalar(q[0,i])!='1': reasons.append(k+'_qc')
     value,error=scalar(v[0,i]),scalar(e[0,i])
     if error<0: reasons.append(k+'_negative_error')
     measurement[k]={'value':value,'units':v.units,'error':error,'qc':scalar(q[0,i])}
    except (ValueError,TypeError): reasons.append(k+'_missing_or_nonfinite')
   if reasons: rejects.update(set(reasons))
   else: eligible.append((i,measurement))
  base={'schema':'szl.argo-teaching-receipt.v1','source_url':ROOT+name,'source_sha256':sha(raw),'source_bytes':len(raw),'argo_doi':'https://doi.org/10.17882/42182','policy':'delayed_mode; profile time/position QC=1; adjusted P/T/S QC=1; finite nonnegative errors; exact source units; first eligible stored level','profile_index':0,'profile_count':len(ds.dimensions['N_PROF']),'float_wmo':1900379,'cycle':int(ds['CYCLE_NUMBER'][0]),'data_mode':mode,'position_qc':position_qc,'time_qc':time_qc,'latitude':coords['LATITUDE'],'longitude':coords['LONGITUDE'],'time_utc':str(num2date(coords['JULD'],ds['JULD'].units)),'levels':levels,'eligible':len(eligible),'rejected':levels-len(eligible),'rejection_reason_counts':dict(rejects),'status':'ANSWER' if eligible else 'ABSTAIN','level_index':eligible[0][0] if eligible else None,'measurements':eligible[0][1] if eligible else {}}
  return {'payload':base,'receipt_sha256':sha(canonical(base))}

def verify(path,receipt):
 return canonical(replay(path))==canonical(receipt)

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('--data',type=pathlib.Path,default=pathlib.Path('data')); p.add_argument('--fetch',action='store_true'); p.add_argument('--out',type=pathlib.Path,default=pathlib.Path('receipts.json')); a=p.parse_args(); a.data.mkdir(parents=True,exist_ok=True)
 out=[]
 for name,digest in PINS.items():
  f=a.data/name
  if not f.exists() and a.fetch:
   with urllib.request.urlopen(ROOT+name,timeout=30) as r: raw=r.read(5_000_001)
   if len(raw)>5_000_000 or sha(raw)!=digest: raise SystemExit('BLOCKED: source changed or exceeded cap: '+name)
   f.write_bytes(raw)
  rec=replay(f); assert verify(f,rec)
  altered=json.loads(canonical(rec)); altered['payload']['eligible']+=1; altered['receipt_sha256']=sha(canonical(altered['payload']))
  assert not verify(f,altered), 'tampered receipt must fail even after rehash'
  out.append(rec)
 a.out.write_bytes(canonical(out)+b'\n'); print(json.dumps({'profiles':len(out),'levels':sum(r['payload']['levels'] for r in out),'eligible':sum(r['payload']['eligible'] for r in out),'replay_checks':len(out),'tamper_rejected':len(out),'receipt_file_sha256':sha(a.out.read_bytes()),'results':[{k:r['payload'][k] for k in ['cycle','status','eligible','level_index','measurements']} for r in out]},indent=2))
if __name__=='__main__': main()
