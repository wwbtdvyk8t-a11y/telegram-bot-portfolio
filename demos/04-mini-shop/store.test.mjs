import test from 'node:test';
import assert from 'node:assert/strict';
import {products,cartLines,changeQty,summarize,checkout,advance} from './store.mjs';

test('basket uses fixed catalog prices and ignores unknown products and invalid counts',()=>{
  assert.deepEqual(summarize({bag:2,mug:1,book:'1',unknown:25,bottle:10}),{count:3,total:2770});
  assert.equal(cartLines({bag:2})[0].lineTotal,1980);
});
test('increment is bounded, decrement removes zero without mutating input',()=>{
  const existing={bag:9,mug:1};
  assert.deepEqual(changeQty(existing,'bag',1),existing);
  assert.deepEqual(changeQty(existing,'mug',-1),{bag:9});
  assert.equal(existing.mug,1);
});
test('different item quantities cannot change prices stored in catalog',()=>{
  const input={bag:2,mug:1};
  const order=checkout(input,'DEMO-123ABC');
  input.bag=1;
  assert.equal(order.lines.find(p=>p.id==='bag').qty,2);
  assert.equal(order.lines[0].price,products[0].price);
  assert.equal(order.total,2770);
});
test('empty checkout and invalid order ID are rejected',()=>{
  assert.throws(()=>checkout({},'DEMO-123ABC'),/пуста/);
  assert.throws(()=>checkout({bag:1},'<script>'),/номер/);
});
test('order progresses through accepted, packing and ready and then stays ready',()=>{
  const one=checkout({bag:1},'DEMO-123ABC');
  const two=advance(one), three=advance(two);
  assert.deepEqual([one.status,two.status,three.status,advance(three).status],['accepted','packing','ready','ready']);
});
test('unknown order state is rejected',()=>{
  assert.throws(()=>advance({status:'paid'}),/не найден/);
});
