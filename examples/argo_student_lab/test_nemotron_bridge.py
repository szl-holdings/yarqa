import unittest
from nemotron_bridge import gate
D={"id":"50:0","cycle":50,"level":0,"measurement":{"TEMP":{"value":24.84,"units":"degree_Celsius","error":.0025,"qc":"1"}},"source_sha256":"a"*64,"source_url":"https://example.invalid/fixture","profile_index":0}
class GateTests(unittest.TestCase):
 def check(self,choice,cycle=50,level=0,candidates=("50:0",)):
  return gate(choice,candidates,[D],cycle,level,"temperature")
 def test_valid(self): self.assertEqual(self.check("50:0")["status"],"ANSWER")
 def test_absent(self): self.assertEqual(self.check("50:0",cycle=1)["status"],"ABSTAIN")
 def test_wrong_level(self): self.assertEqual(self.check("50:0",level=1)["status"],"ABSTAIN")
 def test_invalid(self): self.assertEqual(self.check({"id":"50:0"})["status"],"ABSTAIN")
 def test_outside(self): self.assertEqual(self.check("50:7")["status"],"ABSTAIN")
 def test_abstain(self): self.assertEqual(self.check("ABSTAIN")["status"],"ABSTAIN")
 def test_empty(self): self.assertEqual(self.check(None)["status"],"ABSTAIN")
if __name__=="__main__": unittest.main(verbosity=2)
