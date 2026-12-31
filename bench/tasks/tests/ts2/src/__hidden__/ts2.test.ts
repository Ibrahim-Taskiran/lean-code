import { renderHook, act } from '@testing-library/react';

import { useDisclosure } from '@/hooks/use-disclosure';

test.each([true, false])('reset returns to initial %s', (initial) => {
  const { result } = renderHook(() => useDisclosure(initial));

  act(() => result.current.toggle());
  expect(result.current.isOpen).toBe(!initial);

  act(() => (result.current as any).reset());
  expect(result.current.isOpen).toBe(initial);
});
