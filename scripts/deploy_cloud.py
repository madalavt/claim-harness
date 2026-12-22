"""Explicit deployment command; never invoked by the application or its startup script."""
import json
import sys
import time
from pathlib import Path

import boto3
from botocore.config import Config


def main():
    manifest = json.loads((Path(__file__).resolve().parents[1] / 'deployment/cloud.json').read_text())
    session = boto3.Session(profile_name=manifest.get('profile') or None, region_name=manifest['region'])
    config = Config(connect_timeout=5, read_timeout=30, retries={'total_max_attempts': 3, 'mode': 'adaptive'})
    iam = session.client('iam', config=config)
    control = session.client('bedrock-agentcore-control', config=config)
    name = manifest['roleName']
    # Refuse to edit an existing role. Review any conflict before changing IAM.
    try:
        iam.get_role(RoleName=name)
    except iam.exceptions.NoSuchEntityException:
        role = iam.create_role(RoleName=name, AssumeRolePolicyDocument=json.dumps(manifest['trustPolicy']),
                               Description='ClaimHarness managed Harness execution role', Tags=[{'Key':'Project','Value':'claim-harness'}])['Role']
        iam.put_role_policy(RoleName=name, PolicyName='ClaimHarnessCloudExecution',
                            PolicyDocument=json.dumps(manifest['permissionsPolicy']))
    else:
        raise RuntimeError('Role already exists; refusing to change its permissions automatically.')
    iam.get_waiter('role_exists').wait(RoleName=name)
    time.sleep(10)  # allow role propagation before AgentCore assumes it
    result = control.create_harness(executionRoleArn=role['Arn'], **manifest['harness'])['harness']
    deadline = time.monotonic()+300
    while result['status'] != 'READY':
        if result['status'].endswith('FAILED') or time.monotonic() > deadline:
            raise RuntimeError('Harness deployment did not become READY; inspect its AWS failure reason.')
        time.sleep(5)
        result = control.get_harness(harnessId=result['harnessId'])['harness']
    print('READY:', result['arn'])
    print('Select this Harness in the application: Settings > Cloud agent.')


if __name__ == '__main__':
    main()
