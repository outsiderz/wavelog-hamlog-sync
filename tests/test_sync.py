import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from sync import Bridge, decode_adif, encode_adif, save

ADIF = '<EOH>\n<CALL:5>N0ABC<NAME:4>Тест<QSO_DATE:8>20260101<TIME_ON:6>120000<MODE:2>FM<BAND:2>2m<EOR>'

class AdifTests(unittest.TestCase):
    def test_unicode(self):
        r = decode_adif(ADIF)[0]
        self.assertIn('<NAME:8>Тест', encode_adif(r,'N0XYZ'))
        self.assertIn('<BAND:2>2M', encode_adif(r,'N0XYZ'))
    def test_malformed(self):
        with self.assertRaises(ValueError):
            decode_adif('<CALL:5>AB')
    def test_wrong_station(self):
        r = decode_adif(ADIF)[0]
        r['STATION_CALLSIGN']='N0ABC'
        with self.assertRaises(ValueError):
            encode_adif(r,'N0XYZ')

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d=Path(self.tmp.name)
        save(d/'config.json',{'wavelog_url':'https://example.invalid','station_id':1,'callsign':'N0XYZ'})
        (d/'wavelog.key').write_text('test-only')
        self.b=Bridge(d)
        save(self.b.tokens,{'access_token':'test','refresh_token':'test','expires_in':3600,'obtained_at':time.time()})
        self.page={'status':'successful','exported_qsos':1,'lastfetchedid':'1','adif':ADIF}
        self.ok={'saved':1,'results':[{'status':'saved','qso_id':42,'synchronization':'complete'}]}
    @patch('sync.api')
    def test_cursor_on_success(self, api):
        api.side_effect=[self.page,self.ok]
        self.b.sync()
        self.assertEqual(json.loads(self.b.cursor.read_text())['last_id'],1)
    @patch('sync.api')
    def test_pending_no_cursor(self, api):
        api.side_effect=[self.page,{'saved':1,'results':[{'status':'saved','qso_id':42,'synchronization':'pending'}]}]
        with self.assertRaises(RuntimeError): self.b.sync()
        self.assertFalse(self.b.cursor.exists())
    @patch('sync.api')
    def test_refresh_failure_not_retried(self, api):
        save(self.b.tokens,{'access_token':'old','refresh_token':'old','expires_in':0,'obtained_at':0})
        api.side_effect=TimeoutError
        with self.assertRaises(TimeoutError): self.b.access()
        with self.assertRaises(RuntimeError): self.b.access()
        self.assertEqual(api.call_count,1)
    @patch('sync.api')
    def test_refresh_success(self, api):
        save(self.b.tokens,{'access_token':'old','refresh_token':'old','expires_in':0,'obtained_at':0})
        api.return_value={'access_token':'new','refresh_token':'rotated','expires_in':3600}
        self.assertEqual(self.b.access(),'new')
        self.assertFalse(self.b.pending.exists())
        self.assertEqual(json.loads(self.b.tokens.read_text())['refresh_token'],'rotated')

if __name__=='__main__': unittest.main()
