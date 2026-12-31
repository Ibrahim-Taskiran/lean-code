import { expect, test } from 'vitest';

import { withLatestComment } from '@/features/discussions/utils/with-latest-comment';

const discussion = (id: string): any => ({ id, title: id, createdAt: 1 });
const comment = (id: string, discussionId: string, createdAt: number): any => ({
  id,
  discussionId,
  createdAt,
  body: id,
});

test('large lists', () => {
  const discussions = Array.from({ length: 12000 }, (_, i) => discussion(`d${i}`));
  const comments = Array.from({ length: 48000 }, (_, i) => comment(`c${i}`, `d${i % 12000}`, i));
  const start = performance.now();
  withLatestComment(discussions, comments);
  expect(performance.now() - start).toBeLessThan(500);
});
