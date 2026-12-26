#!/usr/bin/env python3
"""Write the existing restricted service-account credentials without logging them."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess


def kubectl_json(*args):
    return json.loads(subprocess.check_output(['kubectl', *args], text=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    secret = kubectl_json('get', 'secret', 'k8s-scheduler-api-token', '-n', 'scheduler-demo', '-o', 'json')
    if secret.get('type') != 'kubernetes.io/service-account-token':
        raise RuntimeError('Expected a service-account token secret')
    if secret['metadata'].get('annotations', {}).get('kubernetes.io/service-account.name') != 'k8s-scheduler-api':
        raise RuntimeError('Secret belongs to a different service account')
    current = kubectl_json('config', 'view', '--minify', '-o', 'json')
    kubeconfig = {
        'apiVersion': 'v1',
        'kind': 'Config',
        'clusters': [{'name': 'scheduler-cluster', 'cluster': {
            'server': current['clusters'][0]['cluster']['server'],
            'certificate-authority-data': secret['data']['ca.crt'],
        }}],
        'users': [{'name': 'scheduler-display', 'user': {
            'token': base64.b64decode(secret['data']['token']).decode(),
        }}],
        'contexts': [{'name': 'scheduler-display', 'context': {
            'cluster': 'scheduler-cluster',
            'user': 'scheduler-display',
            'namespace': 'scheduler-demo',
        }}],
        'current-context': 'scheduler-display',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = args.output.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(kubeconfig, stream)
    temporary.chmod(0o600)
    temporary.replace(args.output)
    print('Restricted service-account kubeconfig prepared')


if __name__ == '__main__':
    main()
