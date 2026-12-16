import assert from 'node:assert/strict';
import extension from '../pi/extensions/circled-numbers.ts';

let transform;
extension({ registerMarkdownTransformer(fn, options) {
  assert.deepEqual(options, { messageTypes: ['assistant'] });
  transform = fn;
} });
const sample = '## 节点 ⑧ 进入 onConfigSlaves()\n```text\n① 创建 DeviceFactory\n  ↓\n② composeBuiltInDeviceApplication(...)\n```';
const expected = sample.replace('⑧', '(8)').replace('①', '(1)').replace('②', '(2)');
assert.equal(transform(sample), expected);
assert.equal(transform('## 节点⑧：进入\n### ①创建\n**⑩** 保存'),
  '## 节点(8)：进入\n### (1)创建\n**(10)** 保存');
assert.equal(transform('⓪ ⑨ ⑩ ⑳'), '(0) (9) (10) (20)');
const literal = 'const a = "①"; `②` [link](https://example.org/③)';
assert.equal(transform(literal), literal);
for (let i = 0; i <= sample.length; i++) {
  const partial = transform(sample.slice(0, i));
  assert.equal(transform(partial), partial);
}
console.log('PASS: assistant headings, flow diagrams, boundaries and streaming prefixes');
