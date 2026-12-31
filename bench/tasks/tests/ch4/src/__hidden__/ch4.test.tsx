import { default as DiscussionsRoute } from '@/app/routes/app/discussions/discussions';
import { renderApp, screen } from '@/testing/test-utils';

test('an empty table has the new text', async () => {
  await renderApp(<DiscussionsRoute />);

  expect(await screen.findByText(/nothing here yet/i)).toBeInTheDocument();
  expect(screen.queryByText(/no entries/i)).not.toBeInTheDocument();
});
