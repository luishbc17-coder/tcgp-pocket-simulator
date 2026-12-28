import io
import json
import unittest
from urllib.error import HTTPError
from unittest.mock import Mock
from tools.outcomes200 import audit, review


class Tests(unittest.TestCase):
    def test_no_retry(self):
        op=Mock(side_effect=HTTPError("https://openrouter.ai",429,"quota",{},None))
        self.assertEqual(review({},"key",op)["http"],429)
        op.assert_called_once()

    def test_free_and_redacted(self):
        op=Mock(return_value=io.BytesIO(b'{"choices":[{"message":{"content":"testsecret"}}]}'))
        result=review({},"testsecret",op)
        self.assertEqual(result["analysis"],"[redacted]")
        self.assertEqual(json.loads(op.call_args.args[0].data)["model"],"openrouter/free")

    def test_missing_key(self):
        op=Mock()
        self.assertEqual(review({},None,op)["status"],"missing_key")
        op.assert_not_called()

    def test_seeds_draws_and_reversal(self):
        rows=[[195000000+i//200*1000+i//100%2*200+i%100,"left","left","left"] for i in range(5600)]
        rows[101][-1]="draw"
        ref=dict(gains=0,losses=1,new_draws=1,lost_draws=0,margins_pp=[-.5]+[0]*27)
        report=dict(rows=rows,checkpoint="digest",test=list(range(8)),summary=dict(pairs=5600,
          invalid=0,promoted=False,versus_parent=ref,versus_planning=ref,
          outcomes=[dict(left=5600,right=0,draw=0)]*2+[dict(left=5599,right=0,draw=1)]))
        self.assertEqual(audit("fresh",report,"digest")["planning"]["worst"][0]["net_by_side"],[0,-1])
        rows[0][0]+=1
        with self.assertRaises(ValueError):
            audit("fresh",report,"digest")
