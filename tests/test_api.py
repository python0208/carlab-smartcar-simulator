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


def test_background_pause_requires_fresh_camera_and_exports_result(monkeypatch, tmp_path):
    import time

    monkeypatch.setattr(app, 'DATA', tmp_path)
    monkeypatch.setattr(app, 'latest_report', None)
    with TestClient(app.app) as client, client.websocket_connect('/ws/ui') as ws:
        client.post('/api/action', json={'type':'reset'})
        assert client.get('/api/experiments/latest-report').status_code == 404

        def action(kind, **data):
            response = client.post('/api/action', json={'type':kind, **data})
            assert response.is_success, response.text
            return response.json()

        def state():
            return client.get('/api/bootstrap').json()['state']

        def wait_for(result):
            for _ in range(80):
                snapshot = state()
                if snapshot['result'] == result:
                    return snapshot
                time.sleep(.015)
            raise AssertionError(snapshot)

        initial = action('drive', speed=.4, steering=0.)['state']
        action('device', camera='front', enabled=True)
        ws.send_json({'type':'visibility', 'visible':False})
        paused = wait_for('paused')
        time.sleep(.1)
        assert state()['time'] == paused['time']
        assert state()['car'] == paused['car']
        assert state()['score'] == paused['score']
        assert client.post('/api/action', json={'type':'resume'}).status_code == 400

        ws.send_json({'type':'visibility', 'visible':True})
        ws.send_json({'type':'ping'})
        for _ in range(60):
            response = client.post('/api/action', json={'type':'resume'})
            if response.is_success:
                break
            time.sleep(.015)
        assert response.is_success, response.text
        pending = wait_for('resuming')
        header = {'camera':'front','epoch':initial['epoch'],'tick':pending['tick'],
                  'time':pending['time'],'width':320,'height':240}
        pixels = bytes([0,0,0]) * (320*240)
        ws.send_bytes(pack({**header,'capture_generation':0}, pixels))
        time.sleep(.12)
        assert state()['result'] == 'resuming'
        assert state()['devices']['front']['frames'] == 0
        ws.send_bytes(pack({**header,'capture_generation':pending['capture_generation']}, pixels))
        after = wait_for('manual')
        assert after['devices']['front']['frames'] == 1
        assert after['control']['active'] is False

        action('stop')
        response = client.get('/api/experiments/latest-report')
        assert response.is_success
        report = response.json()
        assert 'attachment' in response.headers['Content-Disposition']
        assert report['schema_version'] == 1 and report['result'] == 'stopped'
        assert len(report['map']['geometry_sha256']) == 64
        assert [e['type'] for e in report['course_events']] == ['paused','resumed','stopped']
        assert (tmp_path/'last-result.json').exists()


def test_load_adas_reference_switches_experiment_and_backs_up_saved_code(monkeypatch, tmp_path):
    monkeypatch.setattr(app, 'DATA', tmp_path)
    monkeypatch.setattr(app, 'sim', app.Simulation())
    (tmp_path/'lane.py').write_text('source draft', encoding='utf-8')
    (tmp_path/'acc_follow.py').write_text('target draft', encoding='utf-8')

    with TestClient(app.app) as client:
        response = client.post('/api/load-example', json={'name':'acc_follow_reference'})
        assert response.is_success, response.text
        loaded = response.json()
        assert loaded['state']['experiment']=='acc_follow'
        assert loaded['code']==client.get('/api/examples/acc_follow_reference').json()['code']
        assert client.get('/api/bootstrap').json()['code']==loaded['code']
        assert {file.read_text(encoding='utf-8') for file in (tmp_path/'history').iterdir()}=={'source draft','target draft'}
        assert client.get('/api/examples/lane_avoid_reference').is_success
        assert client.get('/api/examples/aeb_reference').is_success
