// SPDX-License-Identifier: MIT
// DEVELOPMENT HARNESS ONLY (not part of the gateway app): the lab page alone, against tools/station_map/lab_preview.py.
import { createRoot } from 'react-dom/client';
import '../../../index.css';
import LabPage from '../LabPage';

document.documentElement.lang = 'he';
document.documentElement.dir = 'rtl';
createRoot(document.getElementById('root')!).render(<div className="h-full overflow-y-auto"><LabPage /></div>);
