import { Link } from 'react-router-dom';
import { PageHeader } from '../components/PageHeader';

export default function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" />
      <div className="state-box">
        <p>There is nothing at this address.</p>
        <Link className="btn" to="/account">
          Go to Account
        </Link>
      </div>
    </>
  );
}
