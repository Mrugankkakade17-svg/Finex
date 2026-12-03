import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AppShell } from './AppShell';
import { setLatestUnreadNotificationCount } from '../services/platformApi';

jest.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    user: { displayName: 'Unrelated mock user', riskProfile: 'MODERATE', avatarUrl: '/mock' },
    isAuthenticated: true,
    toggleAuth: jest.fn(),
    logout: jest.fn(),
  }),
}));

test.each(['/risk', '/onboarding', '/consent'])(
  'educational pilot shell does not present a mock identity or precomputed risk at %s',
  (path) => {
    render(
      <MemoryRouter initialEntries={[path]}>
        <AppShell>
          <p>Pilot</p>
        </AppShell>
      </MemoryRouter>,
    );
    expect(screen.queryByText('Unrelated mock user')).not.toBeInTheDocument();
    expect(screen.queryByText('MODERATE Risk')).not.toBeInTheDocument();
    expect(screen.getByText('No saved assessment')).toBeInTheDocument();
    expect(screen.getByText('Good Money Energy')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Mock Auth:/ })).not.toBeInTheDocument();
  },
);

test('mobile navigation exposes its state and closes after selecting a route', () => {
  render(
    <MemoryRouter initialEntries={['/risk']}>
      <AppShell>
        <p>Pilot</p>
      </AppShell>
    </MemoryRouter>,
  );
  const toggle = screen.getByRole('button', { name: 'Toggle navigation' });
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute('aria-expanded', 'true');
  fireEvent.click(screen.getByRole('link', { name: 'Onboarding' }));
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
});

test('shows and clears Smart Alerts unread notification indicator', () => {
  setLatestUnreadNotificationCount(2);
  render(
    <MemoryRouter initialEntries={['/dashboard']}>
      <AppShell>
        <p>Home</p>
      </AppShell>
    </MemoryRouter>,
  );
  expect(screen.getByTestId('appshell-alerts-unread-badge')).toHaveTextContent('2');

  act(() => {
    setLatestUnreadNotificationCount(0);
  });
  expect(screen.queryByTestId('appshell-alerts-unread-badge')).not.toBeInTheDocument();
  act(() => {
    setLatestUnreadNotificationCount(null);
  });
});

test('AppShell navigation exposes /scam-check route link', () => {
  render(
    <MemoryRouter initialEntries={['/dashboard']}>
      <AppShell>
        <p>Workspace</p>
      </AppShell>
    </MemoryRouter>,
  );
  const scamLink = screen.getByRole('link', { name: 'Scam Check' });
  expect(scamLink).toHaveAttribute('href', '/scam-check');
});

test('AppShell navigation exposes /news route link', () => {
  render(
    <MemoryRouter initialEntries={['/dashboard']}>
      <AppShell>
        <p>Workspace</p>
      </AppShell>
    </MemoryRouter>,
  );
  const newsLink = screen.getByRole('link', { name: 'News' });
  expect(newsLink).toHaveAttribute('href', '/news');
});
