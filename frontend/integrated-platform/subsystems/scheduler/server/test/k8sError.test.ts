import assert from 'node:assert/strict';
import { test } from 'node:test';
import { describeK8sError } from '../src/k8sError.js';

/**
 * 复刻 Kubernetes 客户端的错误格式：它把整个响应体塞进引号里，于是响应体自身的
 * 转义（例如对象名里的引号）会被再转义一层。
 */
function httpError(status: number, statusBody: string) {
  return new Error(
    `HTTP-Code: ${status} Message: Unknown API Status Code! Body: ${JSON.stringify(statusBody)} Headers: {"content-type":"application/json"}`,
  );
}

const notFoundStatusBody = JSON.stringify({
  kind: 'Status',
  apiVersion: 'v1',
  status: 'Failure',
  message: 'pods "demo-pod-1" not found',
  reason: 'NotFound',
  details: { name: 'demo-pod-1', kind: 'pods' },
  code: 404,
});

test('describeK8sError recognises an already-deleted object and keeps the reason', () => {
  const info = describeK8sError(httpError(404, notFoundStatusBody));

  assert.equal(info.notFound, true);
  assert.equal(info.message, 'pods "demo-pod-1" not found');
});

test('describeK8sError keeps a plain network error on one short line', () => {
  const info = describeK8sError(new Error('connect ECONNREFUSED 10.166.33.158:6443'));

  assert.equal(info.notFound, false);
  assert.equal(info.message, 'connect ECONNREFUSED 10.166.33.158:6443');
});

test('describeK8sError trims a long single-line message', () => {
  const info = describeK8sError(new Error('x'.repeat(400)));

  assert.equal(info.notFound, false);
  assert.equal(info.message.length, 161);
  assert.ok(info.message.endsWith('…'));
});

test('describeK8sError copes with a thrown non-Error value', () => {
  const info = describeK8sError('pods "demo-pod-2" not found');

  assert.equal(info.notFound, true);
  assert.equal(info.message, 'pods "demo-pod-2" not found');
});
