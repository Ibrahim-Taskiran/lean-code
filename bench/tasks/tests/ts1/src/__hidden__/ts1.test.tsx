import ProfileRoute from '@/app/routes/app/profile';
import { createUser, renderApp, screen } from '@/testing/test-utils';

test('profile shows when the user joined', async () => {
  const user = await createUser({
    createdAt: new Date(2021, 2, 5, 12).getTime(),
  });
  await renderApp(<ProfileRoute />, { user });

  expect(await screen.findByText(/member since/i)).toBeInTheDocument();
  expect(screen.getByText(/March 5, 2021/)).toBeInTheDocument();
});
