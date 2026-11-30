from fastapi.testclient import TestClient
import app
from smartcar_sim.protocol import pack

def test_loopback_origin_and_validation():
    with TestClient(app.app) as client:
        assert client.get('/api/health').json()['application']=='carlab'
        assert client.post('/api/action',json={'type':'experiment','experiment':'invalid'}).status_code==400
        assert client.post('/api/action',headers={'origin':'https://unrelated.example'},json={'type':'reset'}).status_code==403
        assert client.post('/api/action',json={'type':'configure','camera':'front','settings':{'fov':200}}).status_code==400
        assert client.get('/api/examples/lane_reference').status_code==200
        assert client.get('/api/examples/../launcher').status_code==404

def test_actual_camera_packet_device_state_and_reset():
    with TestClient(app.app) as client:
        client.post('/api/action',json={'type':'reset'})
        assert client.get('/api/frame/front').status_code==404
        with client.websocket_connect('/ws/ui') as ws:
            first=ws.receive_json()['state']
            assert not first['devices']['front']['enabled']
            client.post('/api/action',json={'type':'device','camera':'front','enabled':True})
            header={'camera':'front','epoch':first['epoch'],'tick':0,'time':0,'width':320,'height':240}
            ws.send_bytes(pack(header,bytes([23,100,200])*(320*240)))
            ack=None
            for _ in range(20):
                packet=ws.receive_json()
                if packet['type']=='frame_ack': ack=packet; break
            assert ack and ack['frame_id']==1
            image=client.get('/api/frame/front')
            assert image.status_code==200 and image.content[:8]==b'\x89PNG\r\n\x1a\n'
            assert client.get('/api/bootstrap').json()['state']['devices']['front']['status']=='running'
            client.post('/api/action',json={'type':'device','camera':'front','enabled':False})
            assert client.get('/api/frame/front').status_code==404
            ws.send_bytes(pack(header,bytes([23,100,200])*(320*240)))
            assert client.get('/api/bootstrap').json()['state']['devices']['front']['frames']==1
