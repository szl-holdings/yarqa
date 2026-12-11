import copy, json, pathlib, tempfile, unittest
import numpy as np
import torch
import student_lab as lab
from argo_replay import replay,verify,canonical,sha
HERE=pathlib.Path(__file__).resolve().parent
DATA=HERE/'data'
class StudentLabTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.report=lab.run(DATA)
  cls.docs,_=lab.load_docs(DATA)
 def test_kernel_selfcheck(self): self.assertTrue(self.report['kernel_selfcheck']['ok'])
 def test_source_parity(self): lab.validate_vendor()
 def test_admission_denominator(self):
  self.assertEqual(len(self.docs),54)
  self.assertEqual(sum(x['payload']['levels'] for x in self.report['profile_receipts']),274)
 def test_five_replays(self):
  for rec in self.report['profile_receipts']:
   self.assertTrue(verify(DATA/pathlib.Path(rec['payload']['source_url']).name,rec))
 def test_receipt_rehashed_tamper(self):
  rec=replay(DATA/'D1900379_050.nc'); rec['payload']['measurements']['TEMP']['value']+=1
  rec['receipt_sha256']=sha(canonical(rec['payload']))
  self.assertFalse(verify(DATA/'D1900379_050.nc',rec))
 def test_source_byte_tamper(self):
  with tempfile.TemporaryDirectory() as t:
   p=pathlib.Path(t)/'D1900379_050.nc'; p.write_bytes((DATA/p.name).read_bytes()+b'x')
   with self.assertRaises(ValueError): replay(p)
 def test_independent_numpy(self):
  self.assertEqual(self.report['numerical_comparisons'],39)
  self.assertLess(self.report['max_abs_vs_independent_numpy'],1e-5)
 def test_no_false_accepts(self):
  self.assertTrue(all(m['negative_false_accepts']==0 for m in self.report['metrics'].values()))
 def test_exact_and_bm25(self):
  for lane in ['exact','bm25']:
   self.assertEqual(self.report['metrics'][lane]['answered_correctly'],8)
 def test_compartment_tradeoff(self):
  self.assertEqual([self.report['metrics'][f'attention_{n}']['answered_correctly'] for n in (1,2,4)],[8,4,3])
 def test_block_boundary_isolation(self):
  torch.set_num_threads(1)
  q=torch.zeros((1,1,6,3)); k=q.clone(); v=torch.ones_like(q)
  baseline=lab.yarqa_attn.yarqa_attn(q,k,v,2)
  v[:,:,3:,:]=77
  changed=lab.yarqa_attn.yarqa_attn(q,k,v,2)
  self.assertTrue(torch.equal(baseline[:,:,:3,:],changed[:,:,:3,:]))
 def test_frozen_query_contract(self):
  self.assertEqual(len(lab.QUERY_SPECS),13)
  self.assertEqual(sum(q[-1] is None for q in lab.QUERY_SPECS),5)
if __name__=='__main__': unittest.main(verbosity=2)
