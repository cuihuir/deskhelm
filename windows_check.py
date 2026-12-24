import json
import time
from http.client import HTTPConnection


def check_web(web, key, demo):
    http = HTTPConnection(web.host, web.port, timeout=5)
    http.request("GET", "/api/snapshot")
    response = http.getresponse()
    response.read()
    assert response.status == 401
    http.request("GET", "/?token=" + web.access_token)
    response = http.getresponse()
    response.read()
    assert response.status == 303
    headers = {"Cookie": response.getheader("Set-Cookie").split(";")[0], "Content-Type": "application/json"}
    http.request("GET", "/", headers=headers)
    assert b"DeskHelm" in http.getresponse().read()
    http.request("GET", "/api/snapshot", headers=headers)
    snapshot = json.load(http.getresponse())
    assert snapshot["connected"] and snapshot["sessions"][0]["lifecycle"] == "active"
    if demo:
        body = dict(key.to_dict(), kind="submit_prompt", text="approve Windows smoke test")
        http.request("POST", "/api/control", json.dumps(body), headers)
        response = http.getresponse()
        assert response.status == 200, response.read()
        response.read()
        time.sleep(1)
        http.request("GET", "/api/snapshot", headers=headers)
        ticket = json.load(http.getresponse())["sessions"][0]["approvals"][0]
        body = dict(key.to_dict(), kind="approve", approval_id=ticket["approval_id"])
        http.request("POST", "/api/control", json.dumps(body), headers)
        response = http.getresponse()
        assert response.status == 200, response.read()
        response.read()
        time.sleep(2)
        http.request("GET", "/api/snapshot", headers=headers)
        assert "模拟会话的回复" in json.dumps(json.load(http.getresponse())["transcripts"], ensure_ascii=False)
    http.close()
    print(key.agent_id, "OK: authenticated Web and Bridge, session ready")
