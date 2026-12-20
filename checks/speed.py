"""Profile picker, bounded receipt parsing. No external requests."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import desktop as d
import ledger as L
import native
from openai_api import Client, ResponseInfo, token_usage


def row(name,**fields):
    return dict(slug=name,display_name=name.upper(),visibility="list",supported_in_api=True,
                supported_reasoning_levels=[{"effort":"max"}],input_modalities=["text","image"],**fields)


class Speed(unittest.TestCase):
    def setUp(self):
        self.rows=[row(d.MODEL,service_tiers=[{"id":"priority"}]),
                   row("gpt-6.2-sol",additional_speed_tiers=["fast","ultrafast"]),row("gpt-test")]
        self.models={x["slug"] for x in self.rows}
        self.entries,self.routes=native.picker(self.rows)

    def test_catalog_exposes_only_advertised_choices(self):
        self.assertEqual(len(self.entries),9)
        self.assertEqual(len(self.routes),9)
        self.assertEqual({r.model for r in self.routes.values() if r.memoryless},self.models)
        self.assertTrue(self.entries[2]["display_name"].endswith(" · Memoryless"))
        self.assertEqual(self.entries[0]["slug"],d.MODEL)
        self.assertNotIn("gpt-test-api-fast",self.routes)
        self.assertNotIn(d.MODEL+"-api-ultrafast",self.routes)
        self.assertIn("gpt-6.2-sol-api-ultrafast",self.routes)
        self.assertEqual(self.entries[1]["input_modalities"],["text","image"])
        self.assertEqual(self.entries[1]["supported_reasoning_levels"],[{"effort":"max"}])
        self.assertTrue(self.entries[1]["display_name"].endswith(" · Fast"))
        self.assertEqual(self.rows[0]["service_tiers"],[{"id":"priority"}])

    def test_relaunch_does_not_multiply_choices(self):
        fresh=self.rows+[dict(self.rows[0],slug="gpt-hidden",visibility="hide"),
                         dict(self.rows[0],slug="gpt-disabled",supported_in_api=False),*self.entries[1:3]]
        with patch.object(d,"models",return_value=fresh):
            self.assertEqual(native.model_catalog(),self.rows)

    def test_speed_mapping_and_compact(self):
        def request(model,compact=False):
            body=dict(model=model,input=[],stream=True,service_tier="priority",reasoning={"effort":"max"})
            return d.inference_params(body,compact,self.models,self.routes)
        for name,(model,tier,memoryless) in self.routes.items():
            if memoryless:
                continue
            response=request(name)
            self.assertEqual(response["model"],model)
            self.assertEqual(response["service_tier"],tier)
            self.assertEqual(response["reasoning"],{"effort":"max"})
            self.assertFalse(response["store"])
            compact=request(name,True)
            self.assertEqual(compact["model"],model)
            self.assertNotIn("service_tier",compact)
        for unknown in (d.MODEL+"-api-ultrafast","gpt-test-api-fast","gpt-unlisted",None,[]):
            with self.assertRaises(L.PluginError):
                request(unknown)

    def test_memoryless_rebuilds_request_with_only_current_input(self):
        image={"type":"input_image","image_url":"data:image/png;base64,AA==","detail":"high"}
        file={"type":"input_file","filename":"note.txt","file_data":"data:text/plain;base64,QQ=="}
        text={"type":"input_text","text":"Compare these."}
        last=dict(type="message",role="user",id="private",content=[
            dict(type="input_text",text='<image name=[Image #1] path="/private/photo.png">'),
            dict(image,metadata="private"),dict(type="input_text",text="</image>"),
            dict(file,filename="/private/note.txt"),text])
        for model in self.models:
            body=dict(model=model+"-api-memoryless",stream=True,store=True,service_tier="priority",
                      input=[dict(type="additional_tools",role="developer",tools=["private"]),
                             dict(role="user",content="private"),dict(role="assistant",content="private"),
                             dict(type="function_call_output",output="private"),last],
                      tools=["private"],instructions="private",conversation="private",
                      prompt_cache_key="private",previous_response_id="private",client_metadata="private",
                      reasoning=dict(effort="high",summary="private"),include=["private"])
            self.assertEqual(d.inference_params(body,False,self.models,self.routes),
                dict(model=model,stream=True,store=False,service_tier="default",reasoning={"effort":"high"},
                     input=[dict(role="user",content=[image,file,text])]))
            with self.assertRaises(L.PluginError):
                d.inference_params(body,True,self.models,self.routes)
        with self.assertRaises(L.PluginError):
            d.inference_params(body,False,self.models,{})

    def test_memoryless_never_replays_stale_messages(self):
        previous=dict(role="user",content="private")
        for tail in (None,dict(role="assistant",content="private"),dict(type="function_call_output"),
                     dict(role="user",content="<environment_context>private</environment_context>"),
                     dict(role="user",content=[]),dict(role="user",content=[dict(type="input_image")]),
                     dict(role="user",content=[dict(type="unexpected")])):
            with self.assertRaises(L.PluginError):
                d.current_message([previous,tail])
        file={"type":"input_file","file_id":"file-1"}
        self.assertEqual(d.current_message([previous,dict(role="user",content=[file])]),
                         dict(role="user",content=[file]))

    def test_one_post_preserves_model_input_and_reads_usage_from_same_stream(self):
        request=dict(model=d.MODEL,stream=True,reasoning={"effort":"medium"},instructions="Be brief.",
                     input=[{"role":"user","content":"Hello"},{"type":"function_call_output",
                            "call_id":"call_1","output":"private"}],tools=[{"type":"web_search"}])
        params=d.inference_params(json.loads(L.encode(request)),False,self.models,self.routes)
        usage=dict(input_tokens=1250,input_tokens_details={"cached_tokens":1024},
                   output_tokens=70,output_tokens_details={"reasoning_tokens":48})
        event=L.encode(dict(type="response.completed",response=dict(output="private",usage=usage)))
        stream=b"data: "+event+b"\r\n\r\n"
        chunks=[]
        with patch("openai_api.http.client.HTTPSConnection") as https:
            connection=https.return_value
            response=connection.getresponse.return_value
            response.status=200
            response.read1.side_effect=[stream[:31],stream[31:],b""]
            response.getheader.return_value=None
            client=Client("test")
            client.desktop_response(False,L.encode(params),lambda _:None,chunks.append)
            connection.request.assert_called_once()
            call=connection.request.call_args
            self.assertEqual(call.args,("POST","/v1/responses"))
            self.assertEqual(json.loads(call.kwargs["body"]),dict(request,service_tier="default",store=False))
        self.assertEqual(b"".join(chunks),stream)
        self.assertEqual(client.receipt["usage"],usage)
        with tempfile.TemporaryDirectory() as tmp,patch.object(native,"BASE",Path(tmp).resolve()):
            info=d.response_info(params,client.receipt)
            info["usage"]["extra"]="private"
            native.report(dict(provider=native.PROVIDER,state="closed",lastResponse=info))
            data=native.status()
            self.assertEqual(data["lastResponse"]["usage"],usage)
            self.assertIn("Tokens in 1,250 / out 70",data["speedNotice"])
            self.assertNotIn("private",json.dumps(data))

    def test_missing_and_invalid_token_counts(self):
        for value in (None,{},[],dict(input_tokens=-1,output_tokens=True),dict(input_tokens="private")):
            self.assertEqual(token_usage(value),{})
        self.assertEqual(token_usage(dict(input_tokens=0,input_tokens_details=dict(cached_tokens=1),
                                         output_tokens=5,output_tokens_details=dict(reasoning_tokens=0))),
                         dict(input_tokens=0,output_tokens=5,output_tokens_details=dict(reasoning_tokens=0)))

    def test_stream_with_chunked_crlf_and_multiple_data_lines(self):
        for separator in (b"\n",b"\r\n"):
            stream=separator.join([b'event: response.output_text.delta',
                b'data: {"type":"response.output_text.delta","delta":"response.completed"}',b'',
                b'event: response.completed',b'data: {"type":"response.completed",',
                b'data: "response":{"service_tier":"fast","reasoning":{"effort":"max"},"output":"private"}}',
                b'',b''])
            for n in (1,3,100,len(stream)):
                reader=ResponseInfo()
                for first in range(0,len(stream),n):
                    reader.feed(stream[first:first+n])
                self.assertEqual(reader.fields,{"serviceTier":"fast","effort":"max"})

    def test_invalid_events_and_excess_data(self):
        reader=ResponseInfo()
        reader.LIMIT=256
        reader.feed(b'data: {"type":"response.completed","response":{"service_tier":"untrusted"}}\n\n')
        reader.feed(b'data: response.completed\n\n')
        reader.feed(b'data: '+b'x'*5000+b'\r\n\r\n')
        self.assertFalse(reader.fields)
        self.assertLessEqual(len(reader.line)+len(reader.data),reader.LIMIT)
        reader.feed(b'data: {"type":"response.completed","response":{"service_tier":"default"}}\r\n\r\n')
        self.assertEqual(reader.fields,{"serviceTier":"default"})

    def test_response_distinguishes_downgrade_no_invention(self):
        request=dict(model=d.MODEL,reasoning={"effort":"max"},service_tier="priority",input=["private"])
        with tempfile.TemporaryDirectory() as tmp,patch.object(native,"BASE",Path(tmp).resolve()):
            native.report({"provider":native.PROVIDER,"state":"running"})
            self.assertIn("Restart",native.status()["speedNotice"])
            for receipt,expected in ((None,"Speed unknown"),({"serviceTier":"default"},"Standard")):
                info=d.response_info(request,receipt)
                native.report({"provider":native.PROVIDER,"state":"running","pickerChoices":6,
                               "lastResponse":dict(info,output="private")})
                data=native.status()
                self.assertNotIn("private",json.dumps(data))
                self.assertIn(expected+" (Fast requested)",data["speedNotice"])


if __name__=="__main__":
    unittest.main()
