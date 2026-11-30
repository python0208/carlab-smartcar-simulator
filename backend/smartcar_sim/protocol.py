import json
import struct

def pack(header, data):
    header=json.dumps(header,separators=(',',':')).encode('utf-8')
    return struct.pack('!I',len(header))+header+data

def unpack(data):
    if len(data)<4: raise ValueError('Invalid frame')
    length=struct.unpack('!I',data[:4])[0]
    if length>32768 or len(data)<4+length: raise ValueError('Invalid header')
    return json.loads(data[4:4+length]), data[4+length:]
