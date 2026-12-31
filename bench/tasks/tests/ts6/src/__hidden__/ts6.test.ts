import { expect, test } from 'vitest';

import { withLatestComment } from '@/features/discussions/utils/with-latest-comment';

const discussion = (id: string): any => ({ id, title: id, createdAt: 1 });
const comment = (id: string, discussionId: string, createdAt: number): any => ({
  id,
  discussionId,
  createdAt,
  body: id,
});

test('adds the newest comment and keeps the order', () => {
  const discussions = [discussion('b'), discussion('a'), discussion('c')];
  const comments = [
    comment('1', 'a', 10),
    comment('2', 'a', 30),
    comment('3', 'a', 20),
    comment('4', 'b', 5),
    comment('5', 'gone', 99),
  ];
  const result = withLatestComment(discussions, comments);
  expect(result.map((d) => [d.id, d.latestComment?.id ?? null])).toEqual([
    ['b', '4'],
    ['a', '2'],
    ['c', null],
  ]);
  expect(result[2].latestComment).toBeNull();
  expect(result[0].title).toBe('b');
  expect(discussions[0]).not.toHaveProperty('latestComment');
  expect(comments.map((c) => c.id)).toEqual(['1', '2', '3', '4', '5']);
});
