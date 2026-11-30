/* Run with node scripts/test-render-motion.cjs. Uses the installed TS compiler, no browser mocks. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('../frontend/node_modules/typescript');
const file = path.join(__dirname, '../frontend/src/render-motion.ts');
const compiled = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const moduleExports = {};
vm.runInNewContext(compiled, { exports: moduleExports, Math });
const { interpolatePose, displayPose } = moduleExports;
const pose = (x, yaw = 0) => ({ x, y: 0, yaw, speed_mps: .5, steering_rad: .1, distance_m: x });
const history = [0, .04, .08, .12].map(t => ({ time: t, arrivedAt: t * 1000, car: pose(t) }));
assert.ok(Math.abs(displayPose(history, 130).x - .05) < 1e-10, '40ms packets interpolate at render time');
assert.ok(displayPose(history, 1000).x === .12, 'network gaps cannot extrapolate vehicle motion');
assert.ok(displayPose(history, 0).x === 0, 'history start is clamped');
assert.equal(displayPose([], 1), undefined);
const halfway = interpolatePose(pose(0, Math.PI - .1), pose(1, -Math.PI + .1), .5);
assert.ok(Math.abs(halfway.yaw - Math.PI) < 1e-10, 'yaw crosses +/-pi by shortest angle');
assert.equal(halfway.x, .5);
assert.equal(interpolatePose(pose(0), pose(1), 10).x, 1);
assert.equal(interpolatePose(pose(0), pose(1), -10).x, 0);
const frames = [120, 136, 152, 168].map(now => displayPose(history, now).x);
assert.ok(frames[1] > frames[0] && frames[2] > frames[1] && frames[3] > frames[2], 'display advances between packets');
console.log('render-motion: 9 checks passed');
