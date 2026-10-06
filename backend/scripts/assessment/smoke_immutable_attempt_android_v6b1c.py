"""ADB proof against the production APK, real Android preferences and hosted DB."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET
import httpx

ADB = r'C:\Users\Lenovo\AppData\Local\Android\sdk\platform-tools\adb.exe'
PACKAGE = 'com.deeplingo.deeplingo_app'
DEVICE = 'emulator-5554'

def adb(*args, binary=False):
    result = subprocess.run([ADB, '-s', DEVICE, *args], capture_output=True, check=False)
    if result.returncode == 1 and args[:2] == ('shell', 'pidof'):
        return ''  # pidof exit 1 is the expected proof that the process is dead.
    if result.returncode:
        raise RuntimeError('Owned Android command failed')
    return result.stdout if binary else result.stdout.decode('utf-8', errors='replace').strip()

def control(command=None):
    return httpx.post('http://127.0.0.1:18103/__proof', json=command or {}, timeout=60).json()

def nodes():
    adb('shell', 'uiautomator', 'dump', '/sdcard/v6b1c-window.xml')
    xml = adb('shell', 'cat', '/sdcard/v6b1c-window.xml')
    return list(ET.fromstring(xml).iter('node'))

def label(node):
    return node.attrib.get('text', '') + '\n' + node.attrib.get('content-desc', '')

def wait(predicate, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for node in nodes():
            if predicate(node):
                return node
        time.sleep(.3)
    raise RuntimeError('Android UI wait expired')

def tap(node):
    values = [int(x) for x in re.findall(r'\d+', node.attrib['bounds'])]
    adb('shell', 'input', 'tap', str((values[0]+values[2])//2), str((values[1]+values[3])//2))
    time.sleep(.5)

def hide_keyboard():
    state = adb('shell', 'dumpsys', 'input_method')
    if 'mInputShown=true' in state or 'mIsInputViewShown=true' in state:
        adb('shell', 'input', 'keyevent', '4')
        time.sleep(.5)

def click(text, exact=False):
    tap(wait(lambda n: n.attrib.get('clickable') == 'true' and (text.casefold() in label(n).casefold() if not exact else text in (n.attrib.get('text'), n.attrib.get('content-desc')))))

def signin(user):
    first = wait(lambda n: 'Home\nTab' in label(n) or n.attrib.get('class') == 'android.widget.EditText')
    if 'Home\nTab' in label(first):
        return
    fields = [n for n in nodes() if n.attrib.get('class') == 'android.widget.EditText']
    tap(fields[0])
    adb('shell', 'input', 'keyevent', '123')
    adb('shell', 'input', 'keyevent', *(['67'] * 128))
    adb('shell', 'input', 'text', user['email'])
    hide_keyboard()
    fields = [n for n in nodes() if n.attrib.get('class') == 'android.widget.EditText']
    tap(fields[1])
    adb('shell', 'input', 'keyevent', '123')
    adb('shell', 'input', 'keyevent', *(['67'] * 128))
    adb('shell', 'input', 'text', user['password'])
    hide_keyboard()
    click('Sign In', exact=True)
    wait(lambda n: 'Home' in label(n))

def practice():
    # Initial auth/onboarding callbacks may finish after the shell first paints.
    # Retry read-only navigation, never an Attempt submission.
    for retry in range(8):
        tap(wait(lambda n: 'Library\nTab' in label(n)))
        try:
            card = wait(lambda n: n.attrib.get('clickable') == 'true' and 'Inside the Mind' in label(n), timeout=8)
            break
        except RuntimeError:
            if retry == 7:
                raise
    tap(card)
    click('Practice', exact=True)

def input_answer(text):
    tap(wait(lambda n: n.attrib.get('class') == 'android.widget.EditText'))
    adb('shell', 'input', 'text', text.replace(' ', '%s'))
    hide_keyboard()

def committed(before):
    for _ in range(100):
        rows = control()['requests']
        if len(rows) > before:
            return rows[-1]
        time.sleep(.3)
    raise RuntimeError('Android POST commit not observed')

def durable_pending():
    files = adb('shell', 'run-as', PACKAGE, 'find', 'files/datastore', '-type', 'f').splitlines()
    for file in files:
        data = adb('exec-out', 'run-as', PACKAGE, 'cat', file, binary=True)
        text = data.decode('utf-8', errors='ignore')
        start = text.find('{"principal_id"')
        if start >= 0:
            value, _ = json.JSONDecoder().raw_decode(text[start:])
            return value, hashlib.sha256(data).hexdigest(), file
    return None, None, None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('--inspect', action='store_true')
    parser.add_argument('--write-harness-config', action='store_true')
    parser.add_argument('--native-harness', action='store_true')
    args = parser.parse_args()
    runtime = json.loads((args.directory / 'runtime.json').read_text())
    if runtime['public_config']['SUPABASE_URL'] != 'https://sqlcckgdfxyrepqawahn.supabase.co':
        raise RuntimeError('Unauthorized harness project')
    user_a = next(x for x in runtime['users'] if x['label'] == 'android')
    user_b = next(x for x in runtime['users'] if x['label'] == 'account_b')
    if args.write_harness_config:
        config = dict(runtime['public_config'])
        for suffix, user in (('A', user_a), ('B', user_b)):
            for key, field in (('EMAIL', 'email'), ('PASSWORD', 'password'), ('ID', 'user_id'), ('ITEM', 'library_item_id')):
                config[f'V6B1C_{key}_{suffix}'] = user[field]
        (args.directory / 'native-harness-config.json').write_text(json.dumps(config))
        print(json.dumps({'private_harness_config_written': True, 'credentials_printed': False}))
        return
    if args.native_harness:
        def gate(name):
            for _ in range(180):
                gates = control()['gates']
                if gates.get('android_native_harness_failure'):
                    raise RuntimeError(gates['android_native_harness_failure']['safe_detail'])
                if gates.get(name):
                    return gates[name]
                time.sleep(1)
            raise RuntimeError('Native Android gate timeout')
        adb('reverse', 'tcp:18103', 'tcp:18103')
        adb('shell', 'am', 'force-stop', PACKAGE)
        adb('install', '-r', r'D:\DeepLingo\deeplingo_app\build\app\outputs\flutter-apk\app-debug.apk')
        control({'evidence': {'android_native_phase1_ready': None, 'android_native_resume_allowed': None, 'android_native_harness_failure': None}})
        adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.MainActivity')
        ready = gate('android_native_phase1_ready')
        pending, storage_hash, storage_file = durable_pending()
        assert pending['principal_id'] == user_a['user_id']
        assert next(iter(pending['records'].values()))['submission_id'] == ready['submission_id']
        old_pid = adb('shell', 'pidof', PACKAGE)
        adb('shell', 'am', 'force-stop', PACKAGE)
        assert not adb('shell', 'pidof', PACKAGE)
        assert durable_pending()[:2] == (pending, storage_hash)
        control({'restart_backend': True})
        control({'evidence': {'android_native_resume_allowed': {'allowed': True}}})
        adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.MainActivity')
        gate('android_native_harness_finished')
        new_pid = adb('shell', 'pidof', PACKAGE)
        assert old_pid and new_pid and old_pid != new_pid
        records = [r for r in control()['requests'] if r['submission_id'] == ready['submission_id']]
        assert len(records) >= 2 and records[0]['receipt_deliberately_lost_after_commit']
        assert sum(r['created'] for r in records) == 1
        assert all(r['attempt_id'] == records[0]['attempt_id'] and r['raw_sha256'] == records[0]['raw_sha256'] for r in records)
        assert records[-1]['created'] is False and not records[-1]['receipt_deliberately_lost_after_commit']
        isolated = control()['gates']['android_principal_isolation']['submission_id']
        assert len([r for r in control()['requests'] if r['submission_id'] == isolated]) == 1
        control({'evidence': {'android_real_process_death_reconciliation': {'harness_type': 'actual Android process using unchanged production Auth/Pending/Practice/Attempt adapters', 'old_android_pid': old_pid, 'new_android_pid': new_pid, 'process_confirmed_dead': True, 'storage_file': storage_file, 'storage_sha256_before_and_after_force_stop': storage_hash, 'submission_id': ready['submission_id'], 'attempt_id': records[0]['attempt_id'], 'committed_response_lost': True, 'original_key_and_payload_reused': True, 'reconciliation_requests': len(records)-1, 'receipts_deliberately_lost': sum(r['receipt_deliberately_lost_after_commit'] for r in records), 'durable_attempt_count': 1}}})
        print(json.dumps({'android_native_process_death': 'PASS', 'android_principal_isolation': 'PASS'}), flush=True)
        return
    if args.inspect:
        # Do not print account fields, passwords or raw learner input.
        print(json.dumps([{'label': label(n) if n.attrib.get('class') != 'android.widget.EditText' and '@' not in label(n) else '[private input]', 'bounds': n.attrib.get('bounds'), 'class': n.attrib.get('class'), 'clickable': n.attrib.get('clickable'), 'focusable': n.attrib.get('focusable')} for n in nodes()]))
        return
    stage = 'install'
    try:
        adb('reverse', 'tcp:18103', 'tcp:18103')
        adb('install', '-r', r'D:\DeepLingo\deeplingo_app\build\app\outputs\flutter-apk\app-debug.apk')
        adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.MainActivity')
        stage = 'real_signin'
        signin(user_a)
        time.sleep(5)
        stage = 'practice_ui'
        practice()
        stage = 'lost_receipt'
        input_answer('v6b1c android learner input')
        before = len(control({'arm_loss': 1})['requests'])
        click('Check', exact=True)
        first = committed(before)
        assert first['receipt_deliberately_lost_after_commit']
        pending, storage_hash, storage_file = durable_pending()
        assert pending['principal_id'] == user_a['user_id']
        item = next(iter(pending['records'].values()))
        assert item['submission_id'] == first['submission_id'] and 'attempt_id' not in item
        stage = 'real_process_death'
        old_pid = adb('shell', 'pidof', PACKAGE)
        assert old_pid
        adb('shell', 'am', 'force-stop', PACKAGE)
        assert not adb('shell', 'pidof', PACKAGE)
        persisted, after_stop_hash, _ = durable_pending()
        assert persisted == pending and after_stop_hash == storage_hash
        control({'restart_backend': True})
        adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.MainActivity')
        stage = 'same_user_restoration'
        wait(lambda n: 'Home' in label(n))
        new_pid = adb('shell', 'pidof', PACKAGE)
        assert new_pid and new_pid != old_pid
        practice()
        wait(lambda n: 'Continue' in label(n))
        reconciled = [r for r in control()['requests'] if r['submission_id'] == first['submission_id']]
        assert len(reconciled) == 2 and reconciled[1]['attempt_id'] == first['attempt_id']
        assert reconciled[1]['created'] is False and reconciled[1]['raw_sha256'] == first['raw_sha256']
        assert durable_pending()[0] is None
        evidence = {'old_android_pid': old_pid, 'new_android_pid': new_pid, 'process_confirmed_dead': True, 'storage_backend': 'SharedPreferencesAsync Android DataStore', 'storage_file': storage_file, 'storage_sha256_before_and_after_force_stop': storage_hash, 'same_user_auth_restored_without_signin': True, 'submission_id': first['submission_id'], 'attempt_id': first['attempt_id'], 'committed_response_lost': True, 'original_key_and_payload_reused': True, 'feedback_rendered': True, 'pending_cleared_after_feedback': True}
        control({'evidence': {'android_real_process_death_reconciliation': evidence}})
        stage = 'principal_isolation_pending'
        click('Continue', exact=True)
        input_answer('v6b1c android isolated pending')
        isolation_before = len(control({'arm_loss': 1})['requests'])
        click('Check', exact=True)
        isolated = committed(isolation_before)
        assert durable_pending()[0]['principal_id'] == user_a['user_id']
        stage = 'principal_isolation_logout'
        adb('shell', 'input', 'keyevent', '4')
        click('Profile')
        click('Sign out', exact=True)
        wait(lambda n: n.attrib.get('class') == 'android.widget.EditText')
        assert durable_pending()[0] is None
        signin(user_b)
        practice()
        wait(lambda n: n.attrib.get('class') == 'android.widget.EditText' or 'Continue' in label(n))
        assert durable_pending()[0] is None
        assert len([r for r in control()['requests'] if r['submission_id'] == isolated['submission_id']]) == 1
        control({'evidence': {'android_principal_isolation': {'pending_user_a': user_a['user_id'], 'user_b': user_b['user_id'], 'submission_id': isolated['submission_id'], 'logout_cleared': True, 'b_did_not_restore_or_reconcile': True}}})
        print(json.dumps({'android_process_death': 'PASS', 'android_principal_isolation': 'PASS'}), flush=True)
    except Exception as exc:
        print(json.dumps({'android_status': 'FAILED', 'stage': stage, 'error_type': type(exc).__name__}), flush=True)
        raise SystemExit(1)

if __name__ == '__main__':
    main()
