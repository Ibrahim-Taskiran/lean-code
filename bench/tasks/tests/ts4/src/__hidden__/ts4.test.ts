import { groupCommentsByDay } from '@/features/comments/utils/group-comments-by-day';

const comment = (id: string, day: number, hour: number) =>
  ({ id, createdAt: new Date(2021, 0, day, hour).getTime() }) as any;

test('groups by local day, newest day first, oldest comment first', () => {
  const input = [
    comment('b', 5, 23),
    comment('c', 9, 1),
    comment('a', 5, 0),
  ];
  const copy = [...input];

  const result = groupCommentsByDay(input);

  expect(result.map((g) => g.day)).toEqual(['2021-01-09', '2021-01-05']);
  expect(result[1].comments.map((c) => c.id)).toEqual(['a', 'b']);
  expect(input).toEqual(copy);
  expect(groupCommentsByDay([])).toEqual([]);
});
