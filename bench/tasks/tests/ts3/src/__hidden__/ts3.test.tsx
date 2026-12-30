import { TeamMembersTable } from '@/features/users/components/team-members-table';
import { rtlRender, screen, within } from '@/testing/test-utils';

const user = {
  id: '1',
  firstName: 'Ada',
  lastName: 'Lovelace',
  email: 'ada@example.com',
  role: 'ADMIN' as const,
  teamId: 't',
  bio: '',
  createdAt: new Date(2021, 2, 5, 12).getTime(),
};

test('lists members with role and join date', () => {
  rtlRender(<TeamMembersTable users={[user]} />);

  const row = screen.getByRole('row', { name: /ada lovelace/i });
  expect(within(row).getByText('ADMIN')).toBeInTheDocument();
  expect(within(row).getByText(/March 5, 2021/)).toBeInTheDocument();
});

test('shows an empty state', () => {
  rtlRender(<TeamMembersTable users={[]} />);

  expect(screen.getByText(/\bno\b/i)).toBeInTheDocument();
});
