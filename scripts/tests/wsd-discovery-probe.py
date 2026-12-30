#!/usr/bin/env python3
"""Check a trial Spaced WSD host from a second machine on an isolated IPv4 LAN."""
import argparse
import http.client
import ipaddress
import socket
import time
import uuid
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

DISCOVERY = 'http://schemas.xmlsoap.org/ws/2005/04/discovery'


def envelope(action, body, destination):
    return f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing"
 xmlns:d="{DISCOVERY}" xmlns:wsdp="http://schemas.xmlsoap.org/ws/2006/02/devprof">
<s:Header><wsa:Action>{action}</wsa:Action>
<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>
<wsa:To>{destination}</wsa:To></s:Header>
<s:Body>{body}</s:Body></s:Envelope>""".encode()


def discover(host):
    request = envelope(DISCOVERY + '/Probe', '<d:Probe><d:Types>wsdp:Device</d:Types></d:Probe>',
                       'urn:schemas-xmlsoap-org:ws:2005:04:discovery')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.sendto(request, ('239.255.255.250', 3702))
        resolving = None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            sock.settimeout(max(0.01, deadline - time.monotonic()))
            data, source = sock.recvfrom(65535)
            if source[0] != host:
                continue
            reply = ET.fromstring(data)
            match = reply.find('.//{*}ProbeMatch')
            if match is None and resolving:
                match = reply.find('.//{*}ResolveMatch')
            if match is None:
                continue
            endpoint = match.findtext('.//{*}Address', '')
            if resolving and endpoint != resolving:
                continue
            uuid.UUID(endpoint)
            addresses = match.findtext('{*}XAddrs', '').split()
            # Python wsdd advertises the transport URL only on Resolve.
            if not addresses and not resolving:
                resolving = endpoint
                body = ('<d:Resolve><wsa:EndpointReference><wsa:Address>'
                        + endpoint + '</wsa:Address></wsa:EndpointReference></d:Resolve>')
                sock.sendto(envelope(DISCOVERY + '/Resolve', body,
                                     'urn:schemas-xmlsoap-org:ws:2005:04:discovery'),
                            ('239.255.255.250', 3702))
            for address in addresses:
                url = urlsplit(address)
                if url.scheme == 'http' and url.hostname == host and url.port in (3702, 5357):
                    return endpoint, url
    raise TimeoutError('No matching ProbeMatch')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host', type=ipaddress.IPv4Address)
    parser.add_argument('--workgroup', default='WORKGROUP')
    parser.add_argument('--check-native-types', action='store_true',
                        help='also verify native UTF-8 variants and rejection cases')
    args = parser.parse_args()
    host = str(args.host)
    endpoint, url = discover(host)
    print('ProbeMatch', url.geturl())
    failed = False
    cases = [('application/soap+xml', 200), ('application/soap+xml; charset=utf-8', 200)]
    if args.check_native_types:
        cases.extend([
            ('Application/SOAP+XML; Charset="UTF-8"', 200),
            ('application/soap+xml;charset=utf-8', 200),
            ('application/soap+xml; charset=iso-8859-1', 400),
            ('application/soap+xml; charset=utf-8extra', 400),
            ('application/soap+xmlx', 400),
            ('text/xml', 400),
        ])
    for content, expected in cases:
        body = envelope('http://schemas.xmlsoap.org/ws/2004/09/transfer/Get', '', endpoint)
        conn = http.client.HTTPConnection(host, url.port, timeout=5)
        try:
            conn.request('POST', url.path, body, {'Content-Type': content})
            reply = conn.getresponse()
            computer = ''
            if reply.status == 200:
                computer = ET.fromstring(reply.read(65536)).findtext('.//{*}Computer', '')
            print(content, reply.status, computer)
            if reply.status != expected or (
                expected == 200 and not computer.casefold().endswith(
                    '/workgroup:' + args.workgroup.casefold())
            ):
                failed = True
        finally:
            conn.close()
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
