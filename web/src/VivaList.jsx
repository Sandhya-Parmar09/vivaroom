export default function VivaList({ vivas, showDocument }) {
  return (
    <ul className="list">
      {vivas.map((v) => (
        <li key={v.id}>
          <div>
            <a href={`#/viva/${v.id}`}>{showDocument ? v.document : new Date(v.created).toLocaleString()}</a>
            <small>
              {showDocument && `${new Date(v.created).toLocaleString()}, `}{v.examiner} examiner
            </small>
          </div>
          {v.finished ? <strong className="red">{v.score}/10</strong>
            : <a className="button plain" href={`#/viva/${v.id}`}>Continue</a>}
        </li>
      ))}
    </ul>
  )
}
