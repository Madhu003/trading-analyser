import AutoPilotPage from '../../pages/AutoPilotPage'
import EmaPositionsPage from '../../pages/EmaPositionsPage'
import EmaSignalPage from '../../pages/EmaSignalPage'

/** EMA dashboard: the Autopilot (plan or builder), every position, and the live signal with the order panel. */
export default function EmaDashboard() {
  return (
    <div className="space-y-4">
      <AutoPilotPage />
      <EmaPositionsPage />
      <EmaSignalPage />
    </div>
  )
}
