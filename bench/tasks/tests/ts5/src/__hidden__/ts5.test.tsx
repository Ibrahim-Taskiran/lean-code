import { default as DiscussionsRoute } from '@/app/routes/app/discussions/discussions';
import {
  createDiscussion,
  createUser,
  renderApp,
  screen,
  userEvent,
  within,
} from '@/testing/test-utils';

test('previews a discussion in a drawer', { timeout: 15000 }, async () => {
  const user = await createUser();
  await createDiscussion({
    teamId: user.teamId,
    authorId: user.id,
    title: 'Release plan',
    body: '# Big heading\n\nsome **bold** text',
    createdAt: new Date(2021, 2, 5, 12).getTime(),
  });
  await renderApp(<DiscussionsRoute />, { user });

  await userEvent.click(
    await screen.findByRole('button', { name: /preview/i }),
  );

  const drawer = await screen.findByRole('dialog');
  expect(
    await within(drawer).findByRole(
      'heading',
      { name: 'Big heading' },
      { timeout: 5000 },
    ),
  ).toBeInTheDocument();
  expect(within(drawer).getByText('bold').tagName).toBe('STRONG');
  expect(within(drawer).getByText('Release plan')).toBeInTheDocument();
  expect(drawer).toHaveTextContent(user.firstName);
  expect(drawer).toHaveTextContent('March 5, 2021');
});
