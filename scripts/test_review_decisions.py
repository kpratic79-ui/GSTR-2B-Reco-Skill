import unittest
from copy import deepcopy
from review_decisions import apply_reference_decisions
class Decisions(unittest.TestCase):
 def setUp(self):
  self.r=dict(row_id='ITCR!66',reference_status='Matching',reference_sha256='a'*64,reference_locator='Synthetic.xlsx!ITCR!66',engine_status='Date mismatch',flags=['date differs','supplier discrepancy'],book_ids=['B1'],two_b_ids=['T2'],amount='-100.05')
 def test_accept_and_preserve(self):
  before=deepcopy(self.r);r=apply_reference_decisions([self.r],user_confirmed=True)[0]
  self.assertEqual(r['overall_decision'],'Matched (user confirmed)');self.assertTrue(r['accepted_by_user']);self.assertEqual(self.r,before)
  for k in before:self.assertEqual(r[k],before[k])
 def test_almost(self):
  self.r['reference_status']='Almost Matching';self.assertEqual(apply_reference_decisions([self.r],user_confirmed=True)[0]['overall_decision'],'Almost matched (user confirmed)')
 def test_string_is_not_approval(self):
  with self.assertRaises(ValueError):apply_reference_decisions([self.r],user_confirmed='false')
 def test_unapproved(self):
  r=apply_reference_decisions([self.r])[0];self.assertFalse(r['accepted_by_user']);self.assertEqual(r['overall_decision'],'Date mismatch')
 def test_unmatched_label(self):
  self.r['reference_status']='Missing'
  with self.assertRaises(ValueError):apply_reference_decisions([self.r],user_confirmed=True)
 def test_bad_provenance(self):
  for field in ['reference_sha256','reference_locator']:
   r=dict(self.r);r[field]=''
   with self.assertRaises(ValueError):apply_reference_decisions([r],user_confirmed=True)
 def test_missing_id(self):
  self.r['row_id']=''
  with self.assertRaises(ValueError):apply_reference_decisions([self.r],user_confirmed=True)
 def test_duplicate_id(self):
  with self.assertRaises(ValueError):apply_reference_decisions([self.r,self.r],user_confirmed=True)
 def test_no_invented_allocation(self):
  self.r['two_b_ids']=[]
  r=apply_reference_decisions([self.r],user_confirmed=True)[0]
  self.assertEqual(r['two_b_ids'],[]);self.assertEqual(r['flags'],self.r['flags'])
if __name__=='__main__':unittest.main()
