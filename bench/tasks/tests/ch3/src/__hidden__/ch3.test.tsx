import { default as DiscussionsRoute } from '@/app/routes/app/discussions/discussions';
import { renderApp, screen, userEvent } from '@/testing/test-utils';

test('the button and the drawer have the new name', async () => {
  await renderApp(<DiscussionsRoute />);

  await userEvent.click(
    await screen.findByRole('button', { name: /new discussion/i }),
  );

  expect(
    await screen.findByRole('dialog', { name: /new discussion/i }),
  ).toBeInTheDocument();
  expect(screen.queryByText(/create discussion/i)).not.toBeInTheDocument();
});
