#!/usr/bin/env python3
# جهاز تسجيل هكفيجن وهمي للاختبار: يرد على اكتشاف SADP، وعلى ISAPI (قائمة القنوات وصورة كل قناة) بمصادقة Digest مثل الحقيقي.
#   python3 tests/fake_nvr.py <http_port> <user> <password>
import hashlib, io, os, socket, struct, sys, threading, time, uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from PIL import Image, ImageDraw

PORT, USER, PW = int(sys.argv[1]), sys.argv[2], sys.argv[3]
REALM, NONCE = 'DS-7608NI', uuid.uuid4().hex
CH = [(1, 'Shelf A'), (2, 'Shelf B'), (3, 'Entrance')]


def sadp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('', 37020))
    mreq = struct.pack('4s4s', socket.inet_aton('239.255.255.250'), socket.inet_aton('0.0.0.0'))
    try: s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    except OSError: pass
    while True:
        data, addr = s.recvfrom(65535)
        if b'<Probe>' in data:
            r = ('<?xml version="1.0" encoding="UTF-8"?><ProbeMatch><Uuid>x</Uuid><Types>inquiry</Types><DeviceType>DS-7608NI-K2</DeviceType>'
                 '<DeviceSN>DS-7608NI-K20820200101</DeviceSN><IPv4Address>127.0.0.1</IPv4Address><HttpPort>%d</HttpPort>'
                 '<DigitalChannelNum>3</DigitalChannelNum><AnalogChannelNum>0</AnalogChannelNum><Activated>true</Activated></ProbeMatch>' % PORT)
            s.sendto(r.encode(), addr)


def ok_digest(h, method):
    a = h.headers.get('Authorization', '')
    if not a.startswith('Digest '): return False
    f = {}
    for part in a[7:].split(','):
        k, _, v = part.strip().partition('='); f[k] = v.strip('"')
    if f.get('username') != USER: return False
    ha1 = hashlib.md5(('%s:%s:%s' % (USER, REALM, PW)).encode()).hexdigest()
    ha2 = hashlib.md5(('%s:%s' % (method, f.get('uri', ''))).encode()).hexdigest()
    exp = hashlib.md5(('%s:%s:%s:%s:%s:%s' % (ha1, f.get('nonce'), f.get('nc'), f.get('cnonce'), f.get('qop'), ha2)).encode()).hexdigest() if f.get('qop') \
        else hashlib.md5(('%s:%s:%s' % (ha1, f.get('nonce'), ha2)).encode()).hexdigest()
    return f.get('response') == exp


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if not ok_digest(self, 'GET'):
            self.send_response(401); self.send_header('WWW-Authenticate', 'Digest realm="%s", qop="auth", nonce="%s"' % (REALM, NONCE)); self.end_headers(); return
        if self.path == '/ISAPI/ContentMgmt/InputProxy/channels':
            body = ('<?xml version="1.0" encoding="UTF-8"?><InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
                    + ''.join('<InputProxyChannel><id>%d</id><name>%s</name></InputProxyChannel>' % c for c in CH) + '</InputProxyChannelList>').encode()
            self.send_response(200); self.send_header('Content-Type', 'application/xml'); self.end_headers(); self.wfile.write(body); return
        if self.path.startswith('/ISAPI/Streaming/channels/') and self.path.endswith('/picture'):
            ch = int(self.path.split('/')[4]) // 100
            im = Image.new('RGB', (640, 360), [(30, 90, 200), (200, 60, 60), (40, 150, 70)][(ch - 1) % 3]); ImageDraw.Draw(im).text((20, 20), 'CH %d' % ch, fill=(255, 255, 255))
            b = io.BytesIO(); im.save(b, 'JPEG')
            self.send_response(200); self.send_header('Content-Type', 'image/jpeg'); self.end_headers(); self.wfile.write(b.getvalue()); return
        self.send_response(404); self.end_headers()


threading.Thread(target=sadp, daemon=True).start()
ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
