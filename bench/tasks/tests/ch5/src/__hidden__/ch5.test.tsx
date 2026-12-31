import { default as DiscussionRoute } from '@/app/routes/app/discussions/discussion';
import {
  createDiscussion,
  createUser,
  renderApp,
  screen,
  userEvent,
  within,
} from '@/testing/test-utils';

test.each([/update discussion/i, /create comment/i])(
  'the form %s has a Save button',
  { timeout: 15000 },
  async (name) => {
    const user = await createUser();
    const discussion = await createDiscussion({ teamId: user.teamId });
    await renderApp(<DiscussionRoute />, {
      user,
      path: '/app/discussions/:discussionId',
      url: `/app/discussions/${discussion.id}`,
    });

    await userEvent.click(await screen.findByRole('button', { name }));

    const drawer = await screen.findByRole('dialog', { name });
    expect(
      within(drawer).getByRole('button', { name: /^save$/i }),
    ).toBeInTheDocument();
    expect(
      within(drawer).queryByRole('button', { name: /submit/i }),
    ).not.toBeInTheDocument();
  },
);
