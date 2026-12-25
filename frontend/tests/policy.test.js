import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../src/pages/recoveryPolicy.js';
const item={source:'razorpay_test',status:'REVIEW',amountPaise:79900};
const scenario={channel:'Email',consent:'granted',confirmed:true,recent:'no'};
test('draft requires valid invoice and explicit permissions',()=>{
  for(const patch of [{status:'PROVIDER_PAID'},{status:'RETRY_PENDING'},{status:'unknown'},{source:'synthetic'},{amountPaise:0}])
    assert.equal(decide({...item,...patch},scenario).draft,null);
  for(const patch of [{consent:'stopped'},{consent:'unknown'},{confirmed:false},{recent:'yes'},{recent:undefined},{channel:'other'}])
    assert.equal(decide(item,{...scenario,...patch}).draft,null);
  assert.equal(decide(item).draft,null);
  assert.match(decide(item,scenario).draft,/₹799/);
  assert.match(decide(item,{...scenario,channel:'SMS'}).draft,/STOP/);
});
