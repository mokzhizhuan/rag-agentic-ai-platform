const { test } = require('node:test');
const assert = require('node:assert/strict');
const { validateChatAttachments: validate, CHAT_ATTACHMENT_EXTENSIONS, CHAT_ATTACHMENT_ACCEPT } = require('../.chat-attachment-test-build/chatAttachmentValidation.js');
const MiB = 1024 * 1024;
const f = (name = 'file.txt', size = 1) => ({ name, size });
test('empty selection allowed', () => assert.equal(validate([]), null));
test('every supported extension accepted', () => { for (const ext of CHAT_ATTACHMENT_EXTENSIONS) assert.equal(validate([f('file'+ext)]), null, ext); });
test('all 38 backend extensions represented', () => assert.equal(CHAT_ATTACHMENT_EXTENSIONS.length, 38));
test('case insensitive extension', () => assert.equal(validate([f('REPORT.PDF')]), null));
test('three files allowed', () => assert.equal(validate([f(),f(),f()]), null));
test('four files rejected', () => assert.match(validate([f(),f(),f(),f()]), /Maximum 3/));
test('exact individual limit allowed', () => assert.equal(validate([f('a.txt',5*MiB)]), null));
test('individual limit plus one rejected', () => assert.match(validate([f('a.txt',5*MiB+1)]), /maximum size/));
test('exact combined limit allowed', () => assert.equal(validate([f('a.txt',5*MiB),f('b.txt',5*MiB)]), null));
test('combined limit plus one rejected', () => assert.match(validate([f('a.txt',5*MiB),f('b.txt',5*MiB),f()]), /combined size/));
test('empty file rejected', () => assert.match(validate([f('a.txt',0)]), /empty file/));
test('unsupported formats rejected', () => { for (const ext of ['.exe','.zip','.png','.jpg','.mp4','.doc','.xls','.ifczip']) assert.match(validate([f('a'+ext)]), /unsupported/); });
test('missing extension rejected', () => assert.match(validate([f('README')]), /unsupported/));
test('hidden filename rejected', () => assert.match(validate([f('.secret.txt')]), /Invalid attachment filename/));
test('blank filename rejected', () => assert.match(validate([f(' ')]), /Invalid attachment filename/));
test('150-character name accepted', () => assert.equal(validate([f('a'.repeat(146)+'.txt')]), null));
test('151-character name rejected', () => assert.match(validate([f('a'.repeat(147)+'.txt')]), /Invalid attachment filename/));
test('unicode filename counts code points', () => assert.equal(validate([f('😀'.repeat(146)+'.txt')]), null));
test('invalid metadata sizes rejected', () => { for (const size of [-1,NaN,Infinity,0.5]) assert.match(validate([f('a.txt',size)]), /invalid file size/); });
test('accept attribute matches allowlist', () => assert.deepEqual(CHAT_ATTACHMENT_ACCEPT.split(','), [...CHAT_ATTACHMENT_EXTENSIONS]));

const { appendChatAttachments: append } = require('../.chat-attachment-test-build/chatAttachmentValidation.js');
test('separate selections accumulate to three files', () => {
    const a=f('a.txt'), b=f('b.txt'), c=f('c.txt');
    const first=append([], [a]);
    const second=append(first.files, [b]);
    assert.deepEqual(append(second.files, [c]), {files:[a,b,c],error:null});
});
test('fourth selection retains previous three files', () => {
    const current=[f('a.txt'),f('b.txt'),f('c.txt')];
    const result=append(current,[f('d.txt')]);
    assert.match(result.error,/Maximum 3/); assert.deepEqual(result.files,current);
});
test('combined size checked across separate selections', () => {
    const current=[f('a.txt',5*MiB),f('b.txt',5*MiB)];
    const result=append(current,[f('c.txt')]);
    assert.match(result.error,/combined size/); assert.deepEqual(result.files,current);
});
test('invalid batch retains existing selection', () => {
    const current=[f('a.txt')]; const result=append(current,[f('b.txt'),f('c.zip')]);
    assert.match(result.error,/unsupported/); assert.deepEqual(result.files,current);
});
test('removing a file frees a slot for another selection', () => {
    const current=[f('a.txt'),f('b.txt'),f('c.txt')].filter(x=>x.name!=='b.txt');
    assert.deepEqual(append(current,[f('d.txt')]),{files:[...current,f('d.txt')],error:null});
});
test('append does not mutate input arrays', () => {
    const current=Object.freeze([f('a.txt')]), selected=Object.freeze([f('b.txt')]);
    assert.equal(append(current,selected).files.length,2); assert.equal(current.length,1); assert.equal(selected.length,1);
});
