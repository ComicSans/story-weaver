/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/.
 *
 * Copyright 2026 Tobias Reithmeier
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const phone = '11111111-1111-1111-1111-111111111111';
const tablet = '22222222-2222-2222-2222-222222222222';
const foreign = '33333333-3333-3333-3333-333333333333';
const runtime = 'com.apple.CoreSimulator.SimRuntime.iOS-26-0';
const phoneType = 'com.apple.CoreSimulator.SimDeviceType.iPhone-17';
const tabletType = 'com.apple.CoreSimulator.SimDeviceType.iPad-Pro';

function inventory() {
  return {
    runtimes: [{ identifier: runtime, version: '26.0', isAvailable: true }],
    devicetypes: [
      { identifier: phoneType, name: 'iPhone 17' },
      { identifier: tabletType, name: 'iPad Pro' },
    ],
    devices: { [runtime]: [
      { name: 'inkle-md iPhone', udid: phone, deviceTypeIdentifier: phoneType, isAvailable: true, state: 'Shutdown' },
      { name: 'inkle-md iPad', udid: tablet, deviceTypeIdentifier: tabletType, isAvailable: true, state: 'Shutdown' },
      { name: 'Another project iPhone', udid: foreign, deviceTypeIdentifier: phoneType, isAvailable: true, state: 'Booted' },
    ] },
  };
}

function select(data, ...args) {
  return spawnSync('python3', [join(root, 'scripts/simulator-devices.py'), ...args], {
    input: JSON.stringify(data), encoding: 'utf8',
  });
}

test('device planning reuses exact project names and leaves foreign devices alone', () => {
  const result = select(inventory(), 'plan', 'all');
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(result.stdout.trim().split('\n'), [
    `iphone|${phone}|${phoneType}|${runtime}`, `ipad|${tablet}|${tabletType}|${runtime}`,
  ]);
});

test('missing devices get only two creation plans on a compatible available runtime', () => {
  const data = inventory();
  data.devices[runtime] = [data.devices[runtime][2]];
  data.runtimes.push({ identifier: 'com.apple.CoreSimulator.SimRuntime.iOS-99-0', version: '99.0', isAvailable: false });
  data.devicetypes.push({ name: 'iPhone future', identifier: 'incompatible', minRuntimeVersion: 99 << 16 });
  const result = select(data, 'plan', 'all');
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout, `iphone||${phoneType}|${runtime}\nipad||${tabletType}|${runtime}\n`);
});

test('ambiguous, unavailable and wrong-family project devices fail before any creation plan', () => {
  for (const change of [
    data => data.devices[runtime].push({ ...data.devices[runtime][0], udid: foreign }),
    data => { data.devices[runtime][1].isAvailable = false; },
    data => { data.devices[runtime][0].deviceTypeIdentifier = tabletType; },
    data => { data.runtimes[0].isAvailable = false; },
  ]) {
    const data = inventory();
    change(data);
    const result = select(data, 'plan', 'all');
    assert.equal(result.status, 65);
    assert.equal(result.stdout, '');
  }
});

test('shutdown verification requires the selected device to exist and be stopped', () => {
  assert.equal(select(inventory(), 'stopped', phone).status, 0);
  assert.equal(select(inventory(), 'stopped', foreign).status, 1);
  assert.equal(select(inventory(), 'stopped', 'missing').status, 1);
});

function hook(command) {
  return spawnSync('python3', [join(root, 'scripts/hook-block-naked-xcodebuild.py')], {
    input: JSON.stringify({ tool_name: 'Bash', tool_input: { command } }), encoding: 'utf8',
  });
}

test('project hook blocks direct commands, wrappers and executable shell content', () => {
  for (const command of [
    'xcodebuild build', '/usr/bin/xcodebuild test', 'env MODE=test xcrun --sdk iphonesimulator xcodebuild build',
    'echo ok && xcrun simctl shutdown all', 'bash -c "xcrun simctl create name type runtime"',
    'echo "$(xcodebuild -version)"', 'bash <<\'EOF\'\nxcrun simctl erase all\nEOF',
    'xcrun simctl spawn booted launchctl list', 'xcrun simctl io booted recordVideo movie.mp4',
    'xcrun simctl privacy booted grant photos app', 'xcrun simctl clone booted copy',
  ]) {
    assert.equal(hook(command).status, 2, command);
  }
});

test('project hook allows scripts, read-only queries and command names as prose', () => {
  for (const command of [
    './scripts/build.sh --device ipad', 'bash scripts/test.sh', 'xcrun simctl list --json',
    'xcrun --find xcodebuild', 'xcrun simctl io booted screenshot image.png',
    'xcrun simctl privacy booted get photos app', 'echo "xcodebuild build"',
    "rg 'xcodebuild|simctl' scripts", 'cat <<\'EOF\'\nxcodebuild build\nEOF',
  ]) {
    assert.equal(hook(command).status, 0, command);
  }
});

// Every external build/simulator command in these orchestration tests is a
// fake executable. No Xcode, Swift build, npm suite or simulator is started.
function sandbox(t, { data = inventory(), fail = '', shutdownFailure = false } = {}) {
  const base = join(root, 'build');
  mkdirSync(base, { recursive: true });
  const dir = mkdtempSync(join(base, 'ci-script-tests-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  mkdirSync(join(dir, 'scripts'));
  mkdirSync(join(dir, 'bin'));
  writeFileSync(join(dir, 'package.json'), '{"type":"commonjs"}');
  for (const name of ['build.sh', 'test.sh', 'simulator-common.sh', 'simulator-devices.py']) {
    copyFileSync(join(root, 'scripts', name), join(dir, 'scripts', name));
  }
  writeFileSync(join(dir, 'scripts/ci-prepare.sh'), '#!/bin/bash\nexit 0\n', { mode: 0o755 });
  writeFileSync(join(dir, 'inventory.json'), JSON.stringify(data));
  const fake = `#!${process.execPath}
const fs = require('node:fs');
const path = require('node:path');
const name = path.basename(process.argv[1]);
const args = process.argv.slice(2);
fs.appendFileSync(process.env.CI_FAKE_LOG, JSON.stringify({ name, args }) + '\\n');
if (name === 'xcrun') {
  if (args[0] !== 'simctl') process.exit(90);
  if (args[1] === 'list') process.stdout.write(fs.readFileSync(process.env.CI_FAKE_INVENTORY));
  else if (args[1] === 'create') console.log(args[2] === 'inkle-md iPhone' ? '${phone}' : '${tablet}');
  else if (!['shutdown', 'bootstatus'].includes(args[1])) process.exit(91);
  if (args[1] === 'shutdown' && process.env.CI_FAKE_SHUTDOWN_FAILURE === 'yes') process.exit(1);
}
if (name === 'xcodebuild' && args[0] === process.env.CI_FAKE_FAIL) process.exit(42);
`;
  for (const name of ['xcrun', 'xcodebuild', 'npm', 'swift']) {
    writeFileSync(join(dir, 'bin', name), fake, { mode: 0o755 });
  }
  return {
    dir,
    run(script, ...args) {
      return spawnSync('/bin/bash', [join(dir, 'scripts', script), ...args], {
        cwd: dir, encoding: 'utf8', env: {
          ...process.env, PATH: `${join(dir, 'bin')}:${process.env.PATH}`,
          LOCAL_CI_DERIVED_DATA: join(dir, 'derived'), CI_FAKE_FAIL: fail,
          CI_FAKE_LOG: join(dir, 'calls.jsonl'), CI_FAKE_INVENTORY: join(dir, 'inventory.json'),
          CI_FAKE_SHUTDOWN_FAILURE: shutdownFailure ? 'yes' : 'no',
        },
      });
    },
    calls() {
      return readFileSync(join(dir, 'calls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
    },
  };
}

test('test entry point builds and tests both destinations serially, then shuts down only its devices', t => {
  const fixture = sandbox(t);
  const result = fixture.run('test.sh');
  assert.equal(result.status, 0, result.stderr);
  const calls = fixture.calls();
  assert.equal(calls.filter(c => c.name === 'npm').length, 1);
  assert.equal(calls.filter(c => c.name === 'swift').length, 1);
  const xcode = calls.filter(c => c.name === 'xcodebuild');
  assert.deepEqual(xcode.map(c => c.args[0]), ['build', 'build', 'test', 'test']);
  assert.deepEqual(xcode.map(c => c.args[c.args.indexOf('-destination') + 1]),
    [phone, tablet, phone, tablet].map(id => `platform=iOS Simulator,id=${id}`));
  for (const call of xcode.filter(c => c.args[0] === 'test')) {
    assert.equal(call.args[call.args.indexOf('-parallel-testing-enabled') + 1], 'NO');
  }
  assert.deepEqual(calls.filter(c => c.args[1] === 'shutdown').map(c => c.args[2]), [phone, tablet]);
  assert(!calls.some(c => c.args.includes('all') || c.args.includes(foreign) || c.args[1] === 'create'));
});

test('a failed Xcode build or test preserves its exit status and shuts down both project devices', t => {
  for (const fail of ['build', 'test']) {
    const fixture = sandbox(t, { fail });
    const result = fixture.run('test.sh');
    assert.equal(result.status, 42, result.stderr);
    assert.deepEqual(fixture.calls().filter(c => c.args[1] === 'shutdown').map(c => c.args[2]), [phone, tablet]);
  }
});

test('missing devices are created once; --device ipad never selects or changes the phone', t => {
  const data = inventory();
  data.devices[runtime] = [];
  const fixture = sandbox(t, { data });
  assert.equal(fixture.run('build.sh', '--device', 'ipad').status, 0);
  const calls = fixture.calls();
  assert.deepEqual(calls.filter(c => c.args[1] === 'create').map(c => c.args[2]), ['inkle-md iPad']);
  assert.deepEqual(calls.filter(c => c.args[1] === 'shutdown').map(c => c.args[2]), [tablet]);
});

test('shutdown failure cannot report success for a device still booted', t => {
  const data = inventory();
  data.devices[runtime][0].state = 'Booted';
  const fixture = sandbox(t, { data, shutdownFailure: true });
  assert.equal(fixture.run('build.sh').status, 1);
});

test('already stopped devices do not turn a successful build into a failure', t => {
  const fixture = sandbox(t, { shutdownFailure: true });
  assert.equal(fixture.run('build.sh').status, 0);
});

test('argument errors and an occupied build lock stop before any simulator command', t => {
  const fixture = sandbox(t);
  assert.equal(fixture.run('build.sh', '--device', 'foreign').status, 64);
  assert.equal(fixture.run('test.sh', '-destination', 'id=foreign').status, 64);
  mkdirSync(join(fixture.dir, 'derived/.inkle-simulators.lock'), { recursive: true });
  assert.equal(fixture.run('build.sh').status, 75);
  assert.throws(() => fixture.calls(), { code: 'ENOENT' });
});

test('ratchet rejects a reintroduced external runner and a missing hook', t => {
  const fixture = sandbox(t);
  const scripts = ['check-simulator-broker-retired.sh', 'ci-prepare.sh', 'hook-block-naked-xcodebuild.py'];
  for (const name of scripts) copyFileSync(join(root, 'scripts', name), join(fixture.dir, 'scripts', name));
  mkdirSync(join(fixture.dir, '.claude'));
  copyFileSync(join(root, '.claude/settings.json'), join(fixture.dir, '.claude/settings.json'));
  copyFileSync(join(root, '.localci.conf'), join(fixture.dir, '.localci.conf'));
  const paths = ['scripts/build.sh', 'scripts/test.sh', 'scripts/ci-prepare.sh',
    'scripts/simulator-common.sh', 'scripts/simulator-devices.py', 'scripts/hook-block-naked-xcodebuild.py',
    '.claude/settings.json', '.localci.conf'];
  writeFileSync(join(fixture.dir, 'bin/git'),
    `#!${process.execPath}\nprocess.stdout.write(${JSON.stringify(paths.join('\0') + '\0')});\n`, { mode: 0o755 });
  assert.equal(fixture.run('check-simulator-broker-retired.sh').status, 0);
  writeFileSync(join(fixture.dir, 'scripts/ci-prepare.sh'), '#!/bin/bash\nnode simulator-broker build\n', { mode: 0o755 });
  const regression = fixture.run('check-simulator-broker-retired.sh');
  assert.equal(regression.status, 1);
  assert.match(regression.stderr, /externer Build-/);
  copyFileSync(join(root, 'scripts/ci-prepare.sh'), join(fixture.dir, 'scripts/ci-prepare.sh'));
  writeFileSync(join(fixture.dir, '.claude/settings.json'), '{}');
  assert.equal(fixture.run('check-simulator-broker-retired.sh').status, 1);
});
